# 校园即时通信与文件传输系统

本项目是一个面向校园局域网或本机多客户端模拟的即时通信与文件传输系统。采用 **C/S 架构**：Python 服务端负责用户、消息与文件转发；客户端为**独立桌面程序**（pywebview 加载内置网页 UI，通过 WebSocket 连接服务端）。同时保留浏览器访问方式（B/S），便于调试与演示。

## 架构说明（C/S vs B/S）

| 模式 | 客户端 | 服务端 | 适用场景 |
|------|--------|--------|----------|
| **C/S（课程要求）** | `campus-client.exe` 或 `src/client/client.py` 桌面程序 | `campus-server.exe` 或 `web_server.py` | 提交作业、局域网多机演示 |
| **B/S（可选）** | 浏览器打开 `http://IP:9010` | 同上 | 开发调试、无需安装客户端 |

## 开发语言与运行环境

- 开发语言：Python 3.11（推荐），最低要求 Python 3.10
- 解释器：CPython
- 第三方依赖：`websockets`（服务端）、`pywebview`（桌面客户端）
- 打包工具：`pyinstaller`（开发依赖）
- 测试框架：`pytest`
- 包管理与运行：`uv`
- 操作系统：Windows、macOS、Linux 均可运行（打包 exe 主要针对 Windows）

## 功能清单

- 服务器端和客户端程序分离，采用 C/S 架构
- 支持用户注册和登录
- 服务器维护在线用户列表
- 客户端可以在左侧会话列表查看好友与群聊
- 好友申请流程：发送申请、对方同意/拒绝、双方互加、离线申请登录后可见
- 支持点对点私聊
- 支持公共聊天室群聊
- 自定义群聊：创建群聊、邀请成员、退出群聊、群主解散群聊
- 聊天记录保存到服务器本地文件（公共聊天室、私聊、各群聊分别存储）
- 客户端可以查看历史聊天记录与按关键词搜索
- 支持点对点文件传输，并显示传输进度
- 支持群聊文件传输（广播给群内在线成员）
- 类微信风格的左侧会话列表和右侧聊天窗口
- 公共聊天室、群聊和不同私聊对象之间支持独立会话切换
- 支持用户退出和异常断开处理，服务器不会直接崩溃

## 目录结构

```text
campus-systom/
  src/                       # 源代码
    server/
      web_server.py          # 服务端：HTTP 9010 + WebSocket 9011
    client/
      client.py              # 桌面客户端（pywebview，C/S 客户端程序）
    web/
      index.html             # 网页 UI（浏览器与桌面客户端共用）
      style.css
      app.js
  test/                      # 单元测试
  build.py                   # PyInstaller 打包脚本
  dist/                      # 打包产物（campus-server.exe / campus-client.exe）
  data/                      # 运行时自动生成，已在 .gitignore 中忽略
  pyproject.toml
  README.md
```

> 说明：`data/` 目录在服务端首次启动时自动创建，用于保存 `users.json` 和聊天记录，不纳入版本管理。

## 环境准备

本项目使用 `uv` 管理。首次准备环境：

```bash
uv venv --python 3.11
uv sync
```

Windows PowerShell 激活虚拟环境（可选，也可直接用 `uv run`）：

```powershell
.venv\Scripts\Activate.ps1
```

## 启动方式一：C/S 桌面客户端（推荐提交）

### 1. 启动服务端

```bash
uv run python src/server/web_server.py
```

或直接运行打包后的 `dist/campus-server.exe`。

服务端监听：

```text
HTTP 页面服务：0.0.0.0:9010   （浏览器 B/S 模式用）
WebSocket 通信：0.0.0.0:9011  （桌面客户端与浏览器均使用）
```

数据文件保存在服务端程序同目录下的 `data/`（打包后为 exe 所在目录）。

### 2. 启动桌面客户端

```bash
uv run python src/client/client.py
```

可选参数：

```bash
uv run python src/client/client.py --host 192.168.1.100 --ws-port 9011
```

或直接双击 `dist/campus-client.exe`。登录页可修改「服务器地址」并点「连接服务器」。**可多开客户端窗口**模拟多个用户。

## 启动方式二：浏览器 B/S 模式（可选）

保持服务端运行，浏览器打开：

```text
http://127.0.0.1:9010
```

在校园局域网内，其他电脑浏览器访问 `http://服务器电脑局域网IP:9010` 即可。

## 打包为 Windows 可执行程序

安装开发依赖后执行：

```bash
uv sync --group dev
uv run python build.py
```

产物在 `dist/`：

```text
dist/campus-server.exe   # 服务端（控制台窗口，先运行）
dist/campus-client.exe   # 桌面客户端（无控制台，可多开）
```

仅打包其中一个：

```bash
uv run python build.py --server-only
uv run python build.py --client-only
```

**注意：**

- 桌面客户端依赖 Windows 的 WebView2 运行时（Win10/11 通常已自带）。
- 首次打包会下载依赖，耗时约 1～3 分钟。
- 将 `campus-server.exe` 与 `campus-client.exe` 分发给他人时，对方无需安装 Python。

## 启动多个客户端

- **C/S**：多次运行 `campus-client.exe` 或 `client.py`，每个窗口登录不同用户。
- **B/S**：多个浏览器标签页访问 `http://127.0.0.1:9010`。

## 运行测试

```bash
uv run pytest
```

测试覆盖服务端的密码哈希、文件名安全处理、聊天记录路径生成等纯逻辑方法。

## 测试步骤（手动验收）

1. 启动服务端：`uv run python src/server/web_server.py`。
2. 浏览器打开 `http://127.0.0.1:9010`，注册并登录用户，例如 `alice`。
3. 再打开一个浏览器标签页，注册并登录另一个用户，例如 `bob`。
4. 登录后左侧会显示“公共聊天室”和在线用户列表。
5. 选择“公共聊天室”发送消息，所有在线客户端都能收到。
6. 在左侧选择某个在线用户进行点对点聊天，不同会话的消息分开显示。
7. 点击“查看历史”，可查看当前会话历史记录，也可输入关键词搜索。
8. 选择接收用户后点击“发送文件”，选择本地文件开始传输。
9. 发送方和接收方界面底部都会显示文件传输进度。
10. 接收成功后浏览器会自动下载文件。
11. 关闭某个客户端后，服务器会自动更新在线用户列表，其他客户端不受影响。

## 数据保存说明

- 用户数据（含好友、好友申请、所属群聊）：`data/users.json`
- 群聊数据（群名、群主、成员）：`data/groups.json`
- 聊天记录目录：`data/chat_history/`
- 公共聊天室记录：`data/chat_history/group_public.jsonl`
- 私聊记录（按用户名自动生成）：`data/chat_history/private_alice_bob.jsonl`
- 群聊记录（按群 ID 自动生成）：`data/chat_history/group_群名_xxxxxxxx.jsonl`

## 通信协议说明

客户端与服务器之间使用 WebSocket 通信，消息内容采用 JSON 格式。

示例私聊消息：

```json
{
  "type": "private_msg",
  "to": "bob",
  "content": "你好"
}
```

示例群聊消息：

```json
{
  "type": "group_msg",
  "content": "大家好"
}
```

文件传输采用分块方式：客户端先发送文件元信息，再将文件内容按块 Base64 编码后发送，接收方按块写入并更新进度条。

## 常见问题

### 浏览器提示无法连接服务器

请确认 `src/server/web_server.py` 已启动，并且访问端口与服务端一致（页面 9010，WebSocket 9011）。

### 局域网内其他电脑无法连接

请确认：

- 服务器电脑和客户端电脑在同一局域网内
- 浏览器访问地址已改成服务器电脑的局域网 IP，例如 `http://服务器IP:9010`
- 防火墙允许 Python 访问网络

### 文件传输失败

请确认接收用户在线。当前版本只支持在线用户之间实时传输文件。
