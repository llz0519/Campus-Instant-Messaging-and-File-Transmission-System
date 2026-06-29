const PUBLIC_CHAT = "公共聊天室";
const DEFAULT_WS_PORT = 9011;
const CHUNK_SIZE = 48 * 1024;

function readLaunchParam(key) {
  const search = new URLSearchParams(window.location.search);
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  return search.get(key) || hash.get(key);
}

const initialServerHost = readLaunchParam("server") || window.location.hostname || "127.0.0.1";
const initialWsPort = Number(readLaunchParam("ws_port")) || DEFAULT_WS_PORT;
const isDesktopClient = readLaunchParam("desktop") === "1";

const state = {
  socket: null,
  username: "",
  password: "",
  serverHost: initialServerHost,
  wsPort: initialWsPort,
  reconnectTimer: null,
  reconnectAttempts: 0,
  reconnecting: false,
  currentConversation: PUBLIC_CHAT,
  conversations: new Map([[PUBLIC_CHAT, []]]),
  friends: [],
  groups: [],
  friendRequests: [],
  onlineUsers: [],
  pendingFiles: new Map(),
  receivingFiles: new Map(),
};

const $ = (id) => document.getElementById(id);

const elements = {
  loginPanel: $("loginPanel"),
  chatPanel: $("chatPanel"),
  usernameInput: $("usernameInput"),
  passwordInput: $("passwordInput"),
  loginBtn: $("loginBtn"),
  registerBtn: $("registerBtn"),
  loginStatus: $("loginStatus"),
  serverHostInput: $("serverHostInput"),
  connectServerBtn: $("connectServerBtn"),
  clientModeHint: $("clientModeHint"),
  selfName: $("selfName"),
  selfAvatar: $("selfAvatar"),
  connectStatus: $("connectStatus"),
  friendInput: $("friendInput"),
  addFriendBtn: $("addFriendBtn"),
  friendStatus: $("friendStatus"),
  friendRequestList: $("friendRequestList"),
  groupNameInput: $("groupNameInput"),
  groupMembersInput: $("groupMembersInput"),
  createGroupBtn: $("createGroupBtn"),
  groupStatus: $("groupStatus"),
  conversationList: $("conversationList"),
  chatTitle: $("chatTitle"),
  chatSubtitle: $("chatSubtitle"),
  inviteMemberBtn: $("inviteMemberBtn"),
  leaveGroupBtn: $("leaveGroupBtn"),
  disbandGroupBtn: $("disbandGroupBtn"),
  messages: $("messages"),
  messageInput: $("messageInput"),
  sendBtn: $("sendBtn"),
  fileBtn: $("fileBtn"),
  fileInput: $("fileInput"),
  transferText: $("transferText"),
  transferProgress: $("transferProgress"),
  historyBtn: $("historyBtn"),
  historyDialog: $("historyDialog"),
  closeHistoryBtn: $("closeHistoryBtn"),
  keywordInput: $("keywordInput"),
  searchHistoryBtn: $("searchHistoryBtn"),
  historyList: $("historyList"),
};

function getServerHost() {
  const fromInput = elements.serverHostInput?.value?.trim();
  if (fromInput) {
    return fromInput;
  }
  return state.serverHost || "127.0.0.1";
}

function wsUrl() {
  return `ws://${getServerHost()}:${state.wsPort}`;
}

function connect(autoLogin = false) {
  if (state.reconnectTimer) {
    clearTimeout(state.reconnectTimer);
    state.reconnectTimer = null;
  }

  state.socket = new WebSocket(wsUrl());

  state.socket.addEventListener("open", () => {
    elements.connectStatus.textContent = "在线";
    state.reconnectAttempts = 0;
    if (autoLogin && state.username && state.password) {
      send({ type: "login", username: state.username, password: state.password });
    } else {
      elements.loginStatus.textContent = "已连接服务器，可以登录或注册";
    }
  });

  state.socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    handleServerMessage(message);
  });

  state.socket.addEventListener("close", () => {
    elements.loginStatus.textContent = "服务器连接已断开";
    elements.connectStatus.textContent = "离线";
    appendMessage(PUBLIC_CHAT, "系统", "已与服务器断开连接", { system: true });
    scheduleReconnect();
  });

  state.socket.addEventListener("error", () => {
    elements.loginStatus.textContent = `连接 ${getServerHost()}:${state.wsPort} 失败，请确认服务端已启动`;
  });
}

function reconnectServer() {
  state.serverHost = getServerHost();
  state.wsPort = Number(elements.serverHostInput?.dataset.wsPort) || state.wsPort;
  if (state.socket) {
    state.socket.close();
    state.socket = null;
  }
  elements.loginStatus.textContent = `正在连接 ${getServerHost()}:${state.wsPort}...`;
  connect(false);
}

function initLoginPanel() {
  if (elements.serverHostInput) {
    elements.serverHostInput.value = initialServerHost;
  }
  if (elements.clientModeHint) {
    elements.clientModeHint.textContent = isDesktopClient ? "桌面客户端（C/S）" : "浏览器客户端（B/S）";
  }
  if (elements.serverHostInput) {
    elements.serverHostInput.dataset.wsPort = String(initialWsPort);
  }
}

function scheduleReconnect() {
  if (!state.username || !state.password || state.reconnectTimer) {
    return;
  }

  state.reconnecting = true;
  state.reconnectAttempts += 1;
  const delay = Math.min(10000, 1000 * state.reconnectAttempts);
  elements.connectStatus.textContent = `重连中...`;
  elements.loginStatus.textContent = `${delay / 1000} 秒后尝试自动重连`;
  state.reconnectTimer = setTimeout(() => connect(true), delay);
}

function send(payload) {
  if (!state.socket || state.socket.readyState !== WebSocket.OPEN) {
    alert("服务器未连接，请先启动网页服务端");
    return false;
  }
  state.socket.send(JSON.stringify(payload));
  return true;
}

function login() {
  const username = elements.usernameInput.value.trim();
  const password = elements.passwordInput.value;
  if (!username || !password) {
    alert("请输入用户名和密码");
    return;
  }
  state.password = password;
  send({ type: "login", username, password });
}

function register() {
  const username = elements.usernameInput.value.trim();
  const password = elements.passwordInput.value;
  if (!username || !password) {
    alert("请输入用户名和密码");
    return;
  }
  send({ type: "register", username, password });
}

function addFriend() {
  const friend = elements.friendInput.value.trim();
  if (!friend) {
    elements.friendStatus.textContent = "请输入好友用户名";
    return;
  }
  send({ type: "friend_request", to: friend });
}

function respondFriendRequest(from, accept) {
  send({ type: "friend_request_response", from, accept });
}

function createGroup() {
  const name = elements.groupNameInput.value.trim();
  const members = splitNames(elements.groupMembersInput.value);
  if (!name) {
    elements.groupStatus.textContent = "请输入群聊名称";
    return;
  }
  send({ type: "create_group", name, members });
}

function inviteMembers() {
  if (!state.currentConversation.startsWith("group_")) {
    return;
  }
  const input = window.prompt("输入要邀请的用户名，多个用逗号分隔");
  if (!input) {
    return;
  }
  const members = splitNames(input);
  if (!members.length) {
    return;
  }
  send({ type: "invite_group_members", group_id: state.currentConversation, members });
}

function leaveGroup() {
  if (!state.currentConversation.startsWith("group_")) {
    return;
  }
  if (!window.confirm("确定退出该群聊吗？")) {
    return;
  }
  send({ type: "leave_group", group_id: state.currentConversation });
}

function disbandGroup() {
  if (!state.currentConversation.startsWith("group_")) {
    return;
  }
  if (!window.confirm("确定解散该群聊吗？该操作不可恢复")) {
    return;
  }
  send({ type: "disband_group", group_id: state.currentConversation });
}

function updateGroupActions() {
  const isGroup = state.currentConversation.startsWith("group_");
  const group = isGroup ? state.groups.find((g) => g.group_id === state.currentConversation) : null;
  const isOwner = Boolean(group && group.owner === state.username);
  elements.inviteMemberBtn.classList.toggle("hidden", !isGroup);
  elements.leaveGroupBtn.classList.toggle("hidden", !isGroup);
  elements.disbandGroupBtn.classList.toggle("hidden", !isOwner);
}

function switchToChat() {
  elements.loginPanel.classList.add("hidden");
  elements.chatPanel.classList.remove("hidden");
  elements.selfName.textContent = state.username;
  elements.selfAvatar.textContent = state.username.slice(0, 1).toUpperCase();
  renderConversations();
  renderMessages();
}

function ensureConversation(name) {
  if (!state.conversations.has(name)) {
    state.conversations.set(name, []);
  }
}

function appendMessage(conversation, sender, content, options = {}) {
  ensureConversation(conversation);
  state.conversations.get(conversation).push({
    sender,
    content,
    mine: Boolean(options.mine),
    system: Boolean(options.system),
    time: options.time || new Date().toLocaleTimeString("zh-CN", { hour12: false }),
    isFile: Boolean(options.isFile),
    filename: options.filename || "",
    fileUrl: options.fileUrl || "",
    fileBlob: options.fileBlob || null,
    savedPath: options.savedPath || "",
  });

  if (state.currentConversation === conversation) {
    renderMessages();
  }
}

function isFriendOnline(name) {
  return state.friends.some((friend) => friend.username === name && friend.online);
}

function renderConversations() {
  elements.conversationList.innerHTML = "";
  const groupItems = state.groups.map((group) => ({ key: group.group_id, name: group.name, kind: "group" }));
  const friendNames = state.friends.map((friend) => friend.username).filter((user) => user !== state.username);
  const friendItems = friendNames.map((name) => ({ key: name, name, kind: "friend" }));
  const items = [{ key: PUBLIC_CHAT, name: PUBLIC_CHAT, kind: "public" }, ...groupItems, ...friendItems];

  items.forEach((itemData) => {
    ensureConversation(itemData.key);
    const { key, name, kind } = itemData;
    const isPublic = kind === "public";
    const isGroup = kind === "group";
    const online = isPublic || isGroup || isFriendOnline(name);
    const item = document.createElement("div");
    item.className = `conversation-item ${isPublic ? "public" : isGroup ? "group" : online ? "online" : "offline"} ${key === state.currentConversation ? "active" : ""}`;
    item.innerHTML = `
      <div class="avatar">${isPublic ? "公" : isGroup ? "群" : name.slice(0, 1).toUpperCase()}</div>
      <div>
        <div class="conversation-name">${escapeHtml(name)}</div>
        <div class="conversation-tip">${isPublic ? "公共聊天室" : isGroup ? `${state.groups.find((g) => g.group_id === key)?.members?.length || 0} 人` : online ? "在线" : "离线"}</div>
      </div>
    `;
    item.addEventListener("click", () => {
      state.currentConversation = key;
      renderConversations();
      renderMessages();
    });
    elements.conversationList.appendChild(item);
  });

  if (!friendNames.length && !state.groups.length) {
    const empty = document.createElement("div");
    empty.className = "friend-empty";
    empty.textContent = "还没有好友和群聊";
    elements.conversationList.appendChild(empty);
  }
}

function renderMessages() {
  const isGroup = state.currentConversation.startsWith("group_");
  const group = isGroup ? state.groups.find((g) => g.group_id === state.currentConversation) : null;
  elements.chatTitle.textContent = group ? group.name : state.currentConversation;
  if (state.currentConversation === PUBLIC_CHAT) {
    elements.chatSubtitle.textContent = "所有在线用户都能收到消息";
  } else if (isGroup) {
    elements.chatSubtitle.textContent = `群成员：${(group?.members || []).join(", ")}`;
  } else {
    elements.chatSubtitle.textContent = isFriendOnline(state.currentConversation) ? "好友在线，可以私聊和传文件" : "好友离线，私聊消息会保存，文件需在线传输";
  }
  updateGroupActions();
  elements.messages.innerHTML = "";

  const messages = state.conversations.get(state.currentConversation) || [];
  messages.forEach((message) => {
    const row = document.createElement("div");
    row.className = `message-row ${message.system ? "system" : message.mine ? "mine" : ""}`;
    const bubble = document.createElement("div");
    bubble.className = "bubble";

    if (!message.system) {
      const meta = document.createElement("div");
      meta.className = "message-meta";
      meta.textContent = `${message.sender} ${message.time}`;
      bubble.appendChild(meta);
    }

    const content = document.createElement("div");
    content.textContent = message.content;
    bubble.appendChild(content);

    if (message.isFile && (message.fileUrl || message.savedPath)) {
      const actions = document.createElement("div");
      actions.className = "file-actions";

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "file-action-btn";
      openBtn.textContent = "打开文件";
      openBtn.addEventListener("click", () => openFileMessage(message));
      actions.appendChild(openBtn);

      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "file-action-btn secondary";
      saveBtn.textContent = "另存为";
      saveBtn.addEventListener("click", () => saveFileMessage(message));
      actions.appendChild(saveBtn);

      bubble.appendChild(actions);

      if (message.savedPath) {
        const pathHint = document.createElement("div");
        pathHint.className = "file-path-hint";
        pathHint.textContent = `已保存：${message.savedPath}`;
        bubble.appendChild(pathHint);
      }
    }

    row.appendChild(bubble);
    elements.messages.appendChild(row);
  });

  elements.messages.scrollTop = elements.messages.scrollHeight;
}

function sendMessage() {
  const content = elements.messageInput.value.trim();
  if (!content) {
    return;
  }
  elements.messageInput.value = "";

  if (state.currentConversation === PUBLIC_CHAT) {
    send({ type: "group_msg", content });
  } else if (state.currentConversation.startsWith("group_")) {
    send({ type: "custom_group_msg", group_id: state.currentConversation, content });
  } else if (send({ type: "private_msg", to: state.currentConversation, content })) {
    appendMessage(state.currentConversation, "我", content, { mine: true });
  }
}

function requestHistory() {
  elements.keywordInput.value = "";
  elements.historyList.innerHTML = "";
  elements.historyDialog.showModal();
  searchHistory();
}

function searchHistory() {
  const keyword = elements.keywordInput.value.trim();
  let chat = "group";
  let target = "";
  if (state.currentConversation !== PUBLIC_CHAT) {
    if (state.currentConversation.startsWith("group_")) {
      chat = "custom_group";
      target = state.currentConversation;
    } else {
      chat = "private";
      target = state.currentConversation;
    }
  }
  send({
    type: "history_request",
    chat,
    target,
    keyword,
  });
}

function renderHistory(messages) {
  elements.historyList.innerHTML = "";
  if (!messages.length) {
    elements.historyList.textContent = "暂无历史记录";
    return;
  }

  messages.forEach((message) => {
    const item = document.createElement("div");
    item.className = "history-item";
    item.innerHTML = `
      <time>${escapeHtml(message.time || "")}</time>
      <div>${escapeHtml(message.from || "")} -> ${escapeHtml(message.to || "")}</div>
      <strong>${escapeHtml(message.content || "")}</strong>
    `;
    elements.historyList.appendChild(item);
  });
}

function renderFriendRequests() {
  elements.friendRequestList.innerHTML = "";
  if (!state.friendRequests.length) {
    elements.friendRequestList.style.display = "none";
    return;
  }
  elements.friendRequestList.style.display = "flex";
  state.friendRequests.forEach((request) => {
    const from = typeof request === "string" ? request : request.from;
    const item = document.createElement("div");
    item.className = "friend-request-item";
    item.innerHTML = `<span>${escapeHtml(from)} 想加你为好友</span>`;
    const actions = document.createElement("div");
    const acceptBtn = document.createElement("button");
    acceptBtn.className = "accept";
    acceptBtn.textContent = "同意";
    acceptBtn.addEventListener("click", () => respondFriendRequest(from, true));
    const rejectBtn = document.createElement("button");
    rejectBtn.className = "reject";
    rejectBtn.textContent = "拒绝";
    rejectBtn.addEventListener("click", () => respondFriendRequest(from, false));
    actions.appendChild(acceptBtn);
    actions.appendChild(rejectBtn);
    item.appendChild(actions);
    elements.friendRequestList.appendChild(item);
  });
}

function handleOfflineMessages(messages) {
  if (!messages.length) {
    return;
  }

  appendMessage(PUBLIC_CHAT, "系统", `收到 ${messages.length} 条离线消息`, { system: true });
  messages.forEach((message) => {
    const conversation = message.from === state.username ? message.to : message.from;
    appendMessage(conversation, message.from, message.content, { time: message.time });
  });
  renderConversations();
}

function chooseFile() {
  if (state.currentConversation === PUBLIC_CHAT) {
    alert("请先选择一个好友或群聊，再发送文件");
    return;
  }
  if (state.currentConversation.startsWith("group_")) {
    elements.fileInput.click();
    return;
  }
  if (!isFriendOnline(state.currentConversation)) {
    alert("好友当前离线，无法传输文件");
    return;
  }
  elements.fileInput.click();
}

async function sendSelectedFile() {
  const file = elements.fileInput.files[0];
  elements.fileInput.value = "";
  if (!file) {
    return;
  }

  const fileId = crypto.randomUUID();
  const isGroup = state.currentConversation.startsWith("group_");
  state.pendingFiles.set(fileId, { file, target: state.currentConversation, sent: 0, isGroup });
  const meta = {
    type: "file_meta",
    file_id: fileId,
    filename: file.name,
    filesize: file.size,
  };
  if (isGroup) {
    meta.group_id = state.currentConversation;
  } else {
    meta.to = state.currentConversation;
  }
  send(meta);
  setProgress(0, `等待接收：${file.name}`);
}

async function startFileTransfer(fileId) {
  const fileInfo = state.pendingFiles.get(fileId);
  if (!fileInfo) {
    return;
  }

  const { file, target, isGroup } = fileInfo;
  const routeKey = isGroup ? "group_id" : "to";
  let offset = 0;
  while (offset < file.size) {
    const chunk = file.slice(offset, offset + CHUNK_SIZE);
    const arrayBuffer = await chunk.arrayBuffer();
    const data = arrayBufferToBase64(arrayBuffer);
    offset += chunk.size;
    send({
      type: "file_chunk",
      file_id: fileId,
      [routeKey]: target,
      data,
      sent: offset,
      filesize: file.size,
    });
    setProgress(Math.round((offset / file.size) * 100), `发送 ${file.name}`);
  }
  send({ type: "file_end", file_id: fileId, [routeKey]: target });
  appendMessage(target, "文件", `已发送文件：${file.name}`, {});
  setProgress(100, `发送完成：${file.name}`);
  state.pendingFiles.delete(fileId);
}

function handleFileMeta(message) {
  const conversation = message.group_id || message.from;
  state.receivingFiles.set(message.file_id, {
    from: message.from,
    conversation,
    filename: message.filename,
    filesize: message.filesize,
    received: 0,
    chunks: [],
  });
  appendMessage(conversation, "文件", `${message.from} 正在发送文件：${message.filename}`);
  setProgress(0, `接收 ${message.filename}`);
}

function handleFileChunk(message) {
  const fileInfo = state.receivingFiles.get(message.file_id);
  if (!fileInfo) {
    return;
  }
  const bytes = base64ToUint8Array(message.data);
  fileInfo.chunks.push(bytes);
  fileInfo.received += bytes.length;
  const percent = fileInfo.filesize ? Math.round((fileInfo.received / fileInfo.filesize) * 100) : 100;
  setProgress(percent, `接收 ${fileInfo.filename}`);
}

function handleFileEnd(message) {
  const fileInfo = state.receivingFiles.get(message.file_id);
  if (!fileInfo) {
    return;
  }
  const blob = new Blob(fileInfo.chunks);
  const fileUrl = URL.createObjectURL(blob);
  finishReceivedFile(fileInfo, blob, fileUrl);
  state.receivingFiles.delete(message.file_id);
}

async function finishReceivedFile(fileInfo, blob, fileUrl) {
  let savedPath = "";

  if (hasDesktopApi()) {
    try {
      const base64 = await blobToBase64(blob);
      savedPath = await window.pywebview.api.save_file(fileInfo.filename, base64);
    } catch (error) {
      console.error("保存文件失败", error);
    }
  } else {
    const link = document.createElement("a");
    link.href = fileUrl;
    link.download = fileInfo.filename;
    link.click();
  }

  appendMessage(fileInfo.conversation, "文件", `已接收文件：${fileInfo.filename}`, {
    isFile: true,
    filename: fileInfo.filename,
    fileUrl,
    fileBlob: blob,
    savedPath,
  });
  setProgress(100, `接收完成：${fileInfo.filename}`);
}

function hasDesktopApi() {
  return Boolean(window.pywebview?.api?.save_file && window.pywebview?.api?.open_path);
}

const VIEWABLE_FILE_EXTENSIONS = new Set([
  "png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "pdf", "txt", "html", "htm",
]);

function isViewableFilename(filename) {
  const ext = filename.split(".").pop()?.toLowerCase() || "";
  return VIEWABLE_FILE_EXTENSIONS.has(ext);
}

async function openFileMessage(message) {
  if (hasDesktopApi() && message.savedPath) {
    const opened = await window.pywebview.api.open_path(message.savedPath);
    if (opened) {
      return;
    }
  }

  if (!message.fileBlob && !message.fileUrl) {
    alert("文件数据已失效，请让对方重新发送");
    return;
  }

  if (hasDesktopApi()) {
    try {
      const base64 = await blobToBase64(message.fileBlob);
      const path = await window.pywebview.api.save_file(message.filename, base64);
      message.savedPath = path;
      await window.pywebview.api.open_path(path);
      renderMessages();
      return;
    } catch (error) {
      console.error("打开文件失败", error);
      alert("打开文件失败，请尝试「另存为」");
      return;
    }
  }

  if (isViewableFilename(message.filename)) {
    window.open(message.fileUrl, "_blank");
    return;
  }

  saveFileMessage(message);
}

function saveFileMessage(message) {
  if (!message.fileUrl) {
    alert("文件数据已失效，请让对方重新发送");
    return;
  }
  const link = document.createElement("a");
  link.href = message.fileUrl;
  link.download = message.filename || "download";
  link.click();
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = reader.result;
      resolve(String(dataUrl).split(",")[1] || "");
    };
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

function setProgress(percent, text) {
  elements.transferProgress.value = percent;
  elements.transferText.textContent = `文件传输进度：${text} ${percent}%`;
}

function handleServerMessage(message) {
  switch (message.type) {
    case "register_result":
      elements.loginStatus.textContent = message.message;
      alert(message.message);
      break;
    case "login_result":
      if (message.success) {
        const wasReconnecting = state.reconnecting;
        state.reconnecting = false;
        state.username = message.username;
        switchToChat();
        appendMessage(PUBLIC_CHAT, "系统", wasReconnecting ? "已重新连接服务器" : "登录成功", { system: true });
      } else {
        elements.loginStatus.textContent = message.message;
        if (state.reconnecting) {
          scheduleReconnect();
        }
      }
      break;
    case "offline_messages":
      handleOfflineMessages(message.messages || []);
      break;
    case "online_users":
      state.onlineUsers = message.users || [];
      state.friends = state.friends.map((friend) => ({
        ...friend,
        online: state.onlineUsers.includes(friend.username),
      }));
      renderConversations();
      renderMessages();
      break;
    case "friend_list":
      state.friends = message.friends || [];
      renderConversations();
      renderMessages();
      break;
    case "friend_requests":
      state.friendRequests = message.requests || [];
      renderFriendRequests();
      break;
    case "group_list":
      state.groups = message.groups || [];
      if (state.currentConversation.startsWith("group_") && !state.groups.some((g) => g.group_id === state.currentConversation)) {
        state.currentConversation = PUBLIC_CHAT;
      }
      renderConversations();
      renderMessages();
      break;
    case "friend_request_notify":
      state.friendRequests.push({ from: message.from, time: message.time });
      renderFriendRequests();
      appendMessage(PUBLIC_CHAT, "系统", `${message.from} 请求添加你为好友`, { system: true });
      break;
    case "friend_request_accepted":
      elements.friendStatus.textContent = `${message.by} 同意了你的好友申请`;
      appendMessage(PUBLIC_CHAT, "系统", `${message.by} 同意了你的好友申请`, { system: true });
      break;
    case "friend_request_result":
      if (message.to) {
        elements.friendStatus.textContent = message.message || "";
        if (message.success) {
          elements.friendInput.value = "";
        }
      } else if (message.from) {
        elements.friendStatus.textContent = message.message || "";
        state.friendRequests = state.friendRequests.filter((r) => (r.from || r) !== message.from);
        renderFriendRequests();
      }
      break;
    case "create_group_result":
      elements.groupStatus.textContent = message.message || "";
      if (message.success) {
        elements.groupNameInput.value = "";
        elements.groupMembersInput.value = "";
        if (message.group) {
          state.currentConversation = message.group.group_id;
          ensureConversation(state.currentConversation);
          renderConversations();
          renderMessages();
        }
      }
      break;
    case "invite_group_members_result":
      elements.groupStatus.textContent = message.message || "";
      alert(message.message || "");
      break;
    case "leave_group_result":
    case "disband_group_result":
      alert(message.message || "");
      if (message.success && message.group_id && state.currentConversation === message.group_id) {
        state.currentConversation = PUBLIC_CHAT;
        renderConversations();
        renderMessages();
      }
      break;
    case "recv_group_msg":
      appendMessage(PUBLIC_CHAT, message.from === state.username ? "我" : message.from, message.content, { mine: message.from === state.username });
      break;
    case "recv_custom_group_msg":
      appendMessage(message.group_id, message.from === state.username ? "我" : message.from, message.content, { mine: message.from === state.username, time: message.time });
      break;
    case "recv_private_msg":
      appendMessage(message.from, message.from, message.content);
      break;
    case "send_result":
      if (!message.success) {
        appendMessage(PUBLIC_CHAT, "系统", message.message, { system: true });
      }
      break;
    case "history_response":
      renderHistory(message.messages || []);
      break;
    case "file_ready":
      startFileTransfer(message.file_id);
      break;
    case "file_meta":
      handleFileMeta(message);
      break;
    case "file_chunk":
      handleFileChunk(message);
      break;
    case "file_end":
      handleFileEnd(message);
      break;
    case "file_error":
      alert(message.message || "文件传输失败");
      setProgress(0, "空闲");
      break;
    case "error":
      alert(message.message || "服务器错误");
      break;
    default:
      break;
  }
}

function arrayBufferToBase64(buffer) {
  let binary = "";
  const bytes = new Uint8Array(buffer);
  bytes.forEach((byte) => {
    binary += String.fromCharCode(byte);
  });
  return btoa(binary);
}

function base64ToUint8Array(base64) {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes;
}

function splitNames(value) {
  return String(value)
    .split(/[\s,，、;；]+/)
    .map((name) => name.trim())
    .filter((name) => name);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

elements.loginBtn.addEventListener("click", login);
elements.registerBtn.addEventListener("click", register);
elements.connectServerBtn?.addEventListener("click", reconnectServer);
elements.addFriendBtn.addEventListener("click", addFriend);
elements.createGroupBtn.addEventListener("click", createGroup);
elements.inviteMemberBtn.addEventListener("click", inviteMembers);
elements.leaveGroupBtn.addEventListener("click", leaveGroup);
elements.disbandGroupBtn.addEventListener("click", disbandGroup);
elements.sendBtn.addEventListener("click", sendMessage);
elements.fileBtn.addEventListener("click", chooseFile);
elements.fileInput.addEventListener("change", sendSelectedFile);
elements.historyBtn.addEventListener("click", requestHistory);
elements.searchHistoryBtn.addEventListener("click", searchHistory);
elements.closeHistoryBtn.addEventListener("click", () => elements.historyDialog.close());
elements.messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});
elements.passwordInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    login();
  }
});
elements.friendInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    addFriend();
  }
});
elements.groupNameInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    createGroup();
  }
});
elements.groupMembersInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    createGroup();
  }
});

initLoginPanel();
connect();
