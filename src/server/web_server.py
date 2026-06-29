import asyncio
import hashlib
import json
import os
import sys
import threading
import uuid
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from websockets.asyncio.server import serve


HTTP_HOST = "0.0.0.0"
HTTP_PORT = 9010
WS_PORT = 9011


def _resolve_app_paths() -> tuple[Path, Path, Path]:
    """解析网页资源目录与数据目录（兼容 PyInstaller 打包后的 frozen 模式）。"""
    if getattr(sys, "frozen", False):
        app_dir = Path(sys.executable).resolve().parent
        web_dir = Path(sys._MEIPASS) / "web"
        data_dir = app_dir / "data"
        return app_dir, web_dir, data_dir

    base_dir = Path(__file__).resolve().parent
    src_dir = base_dir.parent
    project_dir = src_dir.parent
    web_dir = src_dir / "web"
    data_dir = project_dir / "data"
    return project_dir, web_dir, data_dir


PROJECT_DIR, WEB_DIR, DATA_DIR = _resolve_app_paths()
HISTORY_DIR = DATA_DIR / "chat_history"
USERS_FILE = DATA_DIR / "users.json"
GROUPS_FILE = DATA_DIR / "groups.json"


class WebChatServer:
    def __init__(self):
        self.users = {}
        self.groups = {}
        self.online_users = {}
        self.lock = asyncio.Lock()
        self._prepare_storage()
        self._load_users()
        self._load_groups()

    def _prepare_storage(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        if not USERS_FILE.exists():
            USERS_FILE.write_text("{}", encoding="utf-8")

    def _load_users(self):
        try:
            self.users = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            self.users = {}
        changed = False
        for user in self.users.values():
            if "friends" not in user:
                user["friends"] = []
                changed = True
            if "offline_messages" not in user:
                user["offline_messages"] = []
                changed = True
            if "friend_requests" not in user:
                user["friend_requests"] = []
                changed = True
            if "groups" not in user:
                user["groups"] = []
                changed = True
        if changed:
            self._save_users()

    def _save_users(self):
        USERS_FILE.write_text(json.dumps(self.users, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_groups(self):
        if not GROUPS_FILE.exists():
            self.groups = {}
            self._save_groups()
            return
        try:
            self.groups = json.loads(GROUPS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            self.groups = {}

    def _save_groups(self):
        GROUPS_FILE.write_text(json.dumps(self.groups, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _now():
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _hash_password(password):
        return hashlib.sha256(password.encode("utf-8")).hexdigest()

    @staticmethod
    def _safe_name(value):
        return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in value)

    def _private_history_path(self, user_a, user_b):
        left, right = sorted([self._safe_name(user_a), self._safe_name(user_b)])
        return HISTORY_DIR / f"private_{left}_{right}.jsonl"

    def _group_history_path(self, group_id=None):
        if group_id is None or group_id == "public":
            return HISTORY_DIR / "group_public.jsonl"
        return HISTORY_DIR / f"group_{self._safe_name(group_id)}.jsonl"

    def _friend_payload(self, username):
        friends = self.users.get(username, {}).get("friends", [])
        return [
            {"username": friend, "online": friend in self.online_users}
            for friend in sorted(friends)
            if friend in self.users
        ]

    def _group_list_payload(self, username):
        return [
            {
                "group_id": gid,
                "name": group.get("name", "未命名群聊"),
                "members": group.get("members", []),
                "owner": group.get("owner", ""),
            }
            for gid, group in sorted(self.groups.items())
            if username in group.get("members", [])
        ]

    def _append_history(self, path, record):
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _read_history(self, path, keyword=""):
        if not path.exists():
            return []

        records = []
        with path.open("r", encoding="utf-8") as file:
            for line in file:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if keyword and keyword not in record.get("content", ""):
                    continue
                records.append(record)
        return records[-200:]

    async def _send_json(self, websocket, payload):
        await websocket.send(json.dumps(payload, ensure_ascii=False))

    async def _broadcast_online_users(self):
        async with self.lock:
            users = sorted(self.online_users.keys())
            sockets = list(self.online_users.values())

        payload = {"type": "online_users", "users": users}
        await asyncio.gather(*(self._send_json(sock, payload) for sock in sockets), return_exceptions=True)

    async def _broadcast_friend_lists(self):
        async with self.lock:
            payloads = [
                (socket, {"type": "friend_list", "friends": self._friend_payload(username)})
                for username, socket in self.online_users.items()
            ]

        await asyncio.gather(*(self._send_json(sock, payload) for sock, payload in payloads), return_exceptions=True)

    async def _broadcast_user_state(self):
        await self._broadcast_online_users()
        await self._broadcast_friend_lists()
        await self._broadcast_group_lists()

    async def _broadcast_group_lists(self):
        async with self.lock:
            payloads = [
                (socket, {"type": "group_list", "groups": self._group_list_payload(username)})
                for username, socket in self.online_users.items()
            ]

        await asyncio.gather(*(self._send_json(sock, payload) for sock, payload in payloads), return_exceptions=True)

    async def _handle_register(self, websocket, message):
        username = message.get("username", "").strip()
        password = message.get("password", "")
        if not username or not password:
            await self._send_json(websocket, {"type": "register_result", "success": False, "message": "用户名和密码不能为空"})
            return

        async with self.lock:
            if username in self.users:
                await self._send_json(websocket, {"type": "register_result", "success": False, "message": "用户名已存在"})
                return
            self.users[username] = {
                "password": self._hash_password(password),
                "friends": [],
                "offline_messages": [],
                "friend_requests": [],
                "groups": [],
            }
            self._save_users()

        await self._send_json(websocket, {"type": "register_result", "success": True, "message": "注册成功，可以登录"})

    async def _handle_login(self, websocket, client, message):
        username = message.get("username", "").strip()
        password = message.get("password", "")

        async with self.lock:
            user = self.users.get(username)
            if not user or user.get("password") != self._hash_password(password):
                await self._send_json(websocket, {"type": "login_result", "success": False, "message": "用户名或密码错误"})
                return
            if username in self.online_users:
                await self._send_json(websocket, {"type": "login_result", "success": False, "message": "该用户已在线"})
                return
            client["username"] = username
            self.online_users[username] = websocket
            offline_messages = user.get("offline_messages", [])
            user["offline_messages"] = []
            if offline_messages:
                self._save_users()

        await self._send_json(websocket, {"type": "login_result", "success": True, "message": "登录成功", "username": username})
        if offline_messages:
            await self._send_json(websocket, {"type": "offline_messages", "messages": offline_messages})
        friend_requests = self.users.get(username, {}).get("friend_requests", [])
        if friend_requests:
            await self._send_json(websocket, {"type": "friend_requests", "requests": friend_requests})
        print(f"[{self._now()}] {username} 登录网页客户端")
        await self._broadcast_user_state()

    async def _handle_private_message(self, websocket, client, message):
        sender = client.get("username")
        target = message.get("to", "").strip()
        content = message.get("content", "")
        if not sender:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return
        if not target or not content:
            await self._send_json(websocket, {"type": "error", "message": "私聊目标和内容不能为空"})
            return

        record = {"chat": "private", "from": sender, "to": target, "content": content, "time": self._now()}
        self._append_history(self._private_history_path(sender, target), record)

        async with self.lock:
            target_socket = self.online_users.get(target)
            if not target_socket and target in self.users:
                self.users[target].setdefault("offline_messages", []).append(record)
                self._save_users()

        if target_socket:
            await self._send_json(target_socket, {"type": "recv_private_msg", **record})
            await self._send_json(websocket, {"type": "send_result", "success": True, "message": "私聊消息已发送"})
        else:
            await self._send_json(websocket, {"type": "send_result", "success": False, "message": f"{target} 当前不在线，消息已保存"})

    async def _handle_group_message(self, websocket, client, message):
        sender = client.get("username")
        content = message.get("content", "")
        if not sender:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return
        if not content:
            return

        record = {"chat": "group", "from": sender, "to": "public", "content": content, "time": self._now()}
        self._append_history(self._group_history_path(), record)

        async with self.lock:
            sockets = list(self.online_users.values())
        await asyncio.gather(*(self._send_json(sock, {"type": "recv_group_msg", **record}) for sock in sockets), return_exceptions=True)

    async def _handle_create_group(self, websocket, client, message):
        username = client.get("username")
        if not username:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return

        name = message.get("name", "").strip()
        if not name:
            await self._send_json(websocket, {"type": "create_group_result", "success": False, "message": "群聊名称不能为空"})
            return

        members = [m.strip() for m in message.get("members", []) if m.strip()]
        if username not in members:
            members.append(username)

        async with self.lock:
            invalid_members = [m for m in members if m not in self.users]
            if invalid_members:
                await self._send_json(websocket, {"type": "create_group_result", "success": False, "message": f"用户不存在: {', '.join(invalid_members)}"})
                return

            group_id = f"group_{self._safe_name(name)}_{uuid.uuid4().hex[:8]}"
            self.groups[group_id] = {"group_id": group_id, "name": name, "owner": username, "members": sorted(members)}
            for member in members:
                if group_id not in self.users[member].setdefault("groups", []):
                    self.users[member]["groups"].append(group_id)
            self._save_groups()
            self._save_users()

        await self._send_json(websocket, {"type": "create_group_result", "success": True, "message": f"群聊 {name} 创建成功", "group": self.groups[group_id]})
        await self._broadcast_group_lists()
        print(f"[{self._now()}] {username} 创建群聊 {name} ({group_id})")

    async def _handle_invite_group_members(self, websocket, client, message):
        username = client.get("username")
        group_id = message.get("group_id", "").strip()
        if not username:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return

        new_members = [m.strip() for m in message.get("members", []) if m.strip()]
        if not new_members:
            await self._send_json(websocket, {"type": "invite_group_members_result", "success": False, "message": "请输入要邀请的用户名", "group_id": group_id})
            return

        async with self.lock:
            group = self.groups.get(group_id)
            if not group or username not in group.get("members", []):
                await self._send_json(websocket, {"type": "invite_group_members_result", "success": False, "message": "群聊不存在或你不在群中", "group_id": group_id})
                return

            invalid = [m for m in new_members if m not in self.users]
            if invalid:
                await self._send_json(websocket, {"type": "invite_group_members_result", "success": False, "message": f"用户不存在: {', '.join(invalid)}", "group_id": group_id})
                return

            added = []
            for member in new_members:
                if member not in group["members"]:
                    group["members"].append(member)
                    self.users[member].setdefault("groups", []).append(group_id)
                    added.append(member)
            group["members"] = sorted(group["members"])
            self._save_groups()
            self._save_users()

        if not added:
            await self._send_json(websocket, {"type": "invite_group_members_result", "success": False, "message": "成员已在群中", "group_id": group_id})
            return

        await self._send_json(websocket, {"type": "invite_group_members_result", "success": True, "message": f"已邀请 {', '.join(added)} 加入群聊", "group_id": group_id})
        await self._broadcast_group_lists()
        print(f"[{self._now()}] {username} 邀请 {', '.join(added)} 加入群聊 {group_id}")

    async def _handle_leave_group(self, websocket, client, message):
        username = client.get("username")
        group_id = message.get("group_id", "").strip()
        if not username:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return

        async with self.lock:
            group = self.groups.get(group_id)
            if not group or username not in group.get("members", []):
                await self._send_json(websocket, {"type": "leave_group_result", "success": False, "message": "群聊不存在或你不在群中", "group_id": group_id})
                return

            group["members"].remove(username)
            user_groups = self.users.get(username, {}).get("groups", [])
            if group_id in user_groups:
                user_groups.remove(group_id)

            if not group["members"]:
                self.groups.pop(group_id, None)
            elif group.get("owner") == username:
                group["owner"] = group["members"][0]
            self._save_groups()
            self._save_users()

        await self._send_json(websocket, {"type": "leave_group_result", "success": True, "message": "已退出群聊", "group_id": group_id})
        await self._broadcast_group_lists()
        print(f"[{self._now()}] {username} 退出群聊 {group_id}")

    async def _handle_disband_group(self, websocket, client, message):
        username = client.get("username")
        group_id = message.get("group_id", "").strip()
        if not username:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return

        async with self.lock:
            group = self.groups.get(group_id)
            if not group:
                await self._send_json(websocket, {"type": "disband_group_result", "success": False, "message": "群聊不存在", "group_id": group_id})
                return
            if group.get("owner") != username:
                await self._send_json(websocket, {"type": "disband_group_result", "success": False, "message": "只有群主可以解散群聊", "group_id": group_id})
                return

            members = list(group.get("members", []))
            self.groups.pop(group_id, None)
            for member in members:
                member_groups = self.users.get(member, {}).get("groups", [])
                if group_id in member_groups:
                    member_groups.remove(group_id)
            self._save_groups()
            self._save_users()

        await self._send_json(websocket, {"type": "disband_group_result", "success": True, "message": "群聊已解散", "group_id": group_id})
        await self._broadcast_group_lists()
        print(f"[{self._now()}] {username} 解散群聊 {group_id}")

    async def _handle_custom_group_message(self, websocket, client, message):
        sender = client.get("username")
        group_id = message.get("group_id", "").strip()
        content = message.get("content", "")
        if not sender:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return
        if not group_id or not content:
            return

        async with self.lock:
            group = self.groups.get(group_id)
            if not group or sender not in group.get("members", []):
                await self._send_json(websocket, {"type": "error", "message": "群聊不存在或你不在该群中"})
                return
            members = list(group.get("members", []))
            sockets = [self.online_users.get(m) for m in members if m in self.online_users]

        record = {"chat": "custom_group", "group_id": group_id, "from": sender, "content": content, "time": self._now()}
        self._append_history(self._group_history_path(group_id), record)

        await asyncio.gather(*(self._send_json(sock, {"type": "recv_custom_group_msg", **record}) for sock in sockets if sock), return_exceptions=True)

    async def _handle_friend_request(self, websocket, client, message):
        username = client.get("username")
        target = message.get("to", "").strip()
        if not username:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return
        if not target:
            await self._send_json(websocket, {"type": "friend_request_result", "success": False, "message": "请输入目标用户名", "to": target})
            return
        if target == username:
            await self._send_json(websocket, {"type": "friend_request_result", "success": False, "message": "不能添加自己为好友", "to": target})
            return

        async with self.lock:
            if target not in self.users:
                await self._send_json(websocket, {"type": "friend_request_result", "success": False, "message": "该用户不存在", "to": target})
                return
            if target in self.users[username].get("friends", []):
                await self._send_json(websocket, {"type": "friend_request_result", "success": False, "message": "已经是好友了", "to": target})
                return

            requests = self.users[target].setdefault("friend_requests", [])
            if any(r.get("from") == username for r in requests):
                await self._send_json(websocket, {"type": "friend_request_result", "success": False, "message": "已经发送过好友申请了", "to": target})
                return

            requests.append({"from": username, "time": self._now()})
            self._save_users()

        await self._send_json(websocket, {"type": "friend_request_result", "success": True, "message": f"已向 {target} 发送好友申请", "to": target})
        target_socket = self.online_users.get(target)
        if target_socket:
            await self._send_json(target_socket, {"type": "friend_request_notify", "from": username, "time": self._now()})
        print(f"[{self._now()}] {username} 向 {target} 发送好友申请")

    async def _handle_friend_request_response(self, websocket, client, message):
        username = client.get("username")
        requester = message.get("from", "").strip()
        accept = bool(message.get("accept", False))
        if not username:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return
        if not requester:
            return

        async with self.lock:
            user = self.users.get(username, {})
            requests = user.get("friend_requests", [])
            request = next((r for r in requests if r.get("from") == requester), None)
            if not request:
                await self._send_json(websocket, {"type": "friend_request_result", "success": False, "message": "没有来自该用户的好友申请"})
                return

            requests.remove(request)
            if accept:
                if requester not in user.setdefault("friends", []):
                    user["friends"].append(requester)
                requester_user = self.users.get(requester, {})
                if username not in requester_user.setdefault("friends", []):
                    requester_user["friends"].append(username)
                self._save_users()
                await self._send_json(websocket, {"type": "friend_request_result", "success": True, "message": f"已同意 {requester} 的好友申请", "from": requester, "accept": True})
                requester_socket = self.online_users.get(requester)
                if requester_socket:
                    await self._send_json(requester_socket, {"type": "friend_request_accepted", "by": username})
                print(f"[{self._now()}] {username} 同意 {requester} 的好友申请")
            else:
                self._save_users()
                await self._send_json(websocket, {"type": "friend_request_result", "success": True, "message": f"已拒绝 {requester} 的好友申请", "from": requester, "accept": False})
                print(f"[{self._now()}] {username} 拒绝 {requester} 的好友申请")

        await self._broadcast_user_state()

    async def _handle_history_request(self, websocket, client, message):
        username = client.get("username")
        if not username:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return

        chat = message.get("chat", "group")
        target = message.get("target", "")
        keyword = message.get("keyword", "")
        if chat == "private":
            history = self._read_history(self._private_history_path(username, target), keyword)
        elif chat == "custom_group":
            history = self._read_history(self._group_history_path(target), keyword)
        else:
            history = self._read_history(self._group_history_path(), keyword)

        await self._send_json(websocket, {"type": "history_response", "chat": chat, "target": target, "messages": history})

    async def _handle_file_meta(self, websocket, client, message):
        sender = client.get("username")
        if not sender:
            await self._send_json(websocket, {"type": "error", "message": "请先登录"})
            return

        file_id = message.get("file_id")
        meta = {
            "type": "file_meta",
            "file_id": file_id,
            "from": sender,
            "filename": os.path.basename(message.get("filename", "unknown")),
            "filesize": int(message.get("filesize", 0)),
        }

        group_id = message.get("group_id", "").strip()
        if group_id:
            async with self.lock:
                group = self.groups.get(group_id)
                if not group or sender not in group.get("members", []):
                    await self._send_json(websocket, {"type": "file_error", "file_id": file_id, "message": "群聊不存在或你不在群中"})
                    return
                sockets = [self.online_users[m] for m in group.get("members", []) if m != sender and m in self.online_users]

            if not sockets:
                await self._send_json(websocket, {"type": "file_error", "file_id": file_id, "message": "群里没有其他在线成员，无法传输文件"})
                return

            meta["group_id"] = group_id
            await asyncio.gather(*(self._send_json(sock, meta) for sock in sockets), return_exceptions=True)
            await self._send_json(websocket, {"type": "file_ready", "file_id": file_id})
            return

        target = message.get("to", "").strip()
        async with self.lock:
            target_socket = self.online_users.get(target)

        if not target_socket:
            await self._send_json(websocket, {"type": "file_error", "file_id": file_id, "message": f"{target} 当前不在线，无法传输文件"})
            return

        await self._send_json(target_socket, meta)
        await self._send_json(websocket, {"type": "file_ready", "file_id": file_id})

    async def _forward_file_payload(self, websocket, client, message):
        sender = client.get("username")
        if not sender:
            return

        payload = dict(message)
        payload["from"] = sender

        group_id = message.get("group_id", "").strip()
        if group_id:
            async with self.lock:
                group = self.groups.get(group_id)
                if not group or sender not in group.get("members", []):
                    return
                sockets = [self.online_users[m] for m in group.get("members", []) if m != sender and m in self.online_users]
            await asyncio.gather(*(self._send_json(sock, payload) for sock in sockets), return_exceptions=True)
            return

        target = message.get("to", "").strip()
        async with self.lock:
            target_socket = self.online_users.get(target)

        if not target_socket:
            await self._send_json(websocket, {"type": "file_error", "file_id": message.get("file_id"), "message": f"{target} 已离线，文件传输中断"})
            return

        payload.pop("to", None)
        await self._send_json(target_socket, payload)

    async def _handle_message(self, websocket, client, raw):
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            await self._send_json(websocket, {"type": "error", "message": "数据格式错误"})
            return

        msg_type = message.get("type")
        if msg_type == "register":
            await self._handle_register(websocket, message)
        elif msg_type == "login":
            await self._handle_login(websocket, client, message)
        elif msg_type == "friend_request":
            await self._handle_friend_request(websocket, client, message)
        elif msg_type == "friend_request_response":
            await self._handle_friend_request_response(websocket, client, message)
        elif msg_type == "create_group":
            await self._handle_create_group(websocket, client, message)
        elif msg_type == "invite_group_members":
            await self._handle_invite_group_members(websocket, client, message)
        elif msg_type == "leave_group":
            await self._handle_leave_group(websocket, client, message)
        elif msg_type == "disband_group":
            await self._handle_disband_group(websocket, client, message)
        elif msg_type == "private_msg":
            await self._handle_private_message(websocket, client, message)
        elif msg_type == "group_msg":
            await self._handle_group_message(websocket, client, message)
        elif msg_type == "custom_group_msg":
            await self._handle_custom_group_message(websocket, client, message)
        elif msg_type == "history_request":
            await self._handle_history_request(websocket, client, message)
        elif msg_type == "file_meta":
            await self._handle_file_meta(websocket, client, message)
        elif msg_type in ("file_chunk", "file_end"):
            await self._forward_file_payload(websocket, client, message)
        elif msg_type == "logout":
            await websocket.close()
        else:
            await self._send_json(websocket, {"type": "error", "message": f"未知消息类型：{msg_type}"})

    async def ws_handler(self, websocket):
        client = {"username": None}
        try:
            async for raw in websocket:
                await self._handle_message(websocket, client, raw)
        finally:
            username = client.get("username")
            if username:
                async with self.lock:
                    if self.online_users.get(username) is websocket:
                        self.online_users.pop(username, None)
                print(f"[{self._now()}] {username} 下线")
                await self._broadcast_user_state()


def start_http_server():
    class WebHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB_DIR), **kwargs)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            super().end_headers()

        def log_message(self, format, *args):
            return

    http_server = ThreadingHTTPServer((HTTP_HOST, HTTP_PORT), WebHandler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    return http_server


async def main():
    chat_server = WebChatServer()
    start_http_server()
    async with serve(chat_server.ws_handler, HTTP_HOST, WS_PORT, max_size=20 * 1024 * 1024):
        print(f"网页客户端地址：http://127.0.0.1:{HTTP_PORT}")
        print(f"WebSocket 服务地址：ws://127.0.0.1:{WS_PORT}")
        print("按 Ctrl+C 停止服务器")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
