"""校园即时通信桌面客户端（C/S 架构客户端程序）。

使用 pywebview 加载内置网页 UI，通过 WebSocket 连接远程或本机服务端。
本地通过临时 HTTP 服务提供页面（避免 file:// 在 WebView2 下无法加载）。
"""
import argparse
import base64
import os
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

import webview

DEFAULT_HOST = "127.0.0.1"
DEFAULT_WS_PORT = 9011
WINDOW_TITLE = "校园即时通信与文件传输系统"
WINDOW_WIDTH = 1180
WINDOW_HEIGHT = 760


class DesktopApi:
    """供网页 JS 调用的桌面能力：保存文件到本地并用系统默认程序打开。"""

    def __init__(self) -> None:
        self.save_dir = Path.home() / "Downloads" / "campus-chat"
        self.save_dir.mkdir(parents=True, exist_ok=True)

    def _safe_filename(self, filename: str) -> str:
        name = re.sub(r'[<>:"/\\|?*]', "_", filename.strip()) or "received_file"
        return name

    def _unique_path(self, filename: str) -> Path:
        safe_name = self._safe_filename(filename)
        path = self.save_dir / safe_name
        if not path.exists():
            return path
        stem = path.stem
        suffix = path.suffix
        index = 1
        while path.exists():
            path = self.save_dir / f"{stem}_{index}{suffix}"
            index += 1
        return path

    def save_file(self, filename: str, data_base64: str) -> str:
        path = self._unique_path(filename)
        path.write_bytes(base64.b64decode(data_base64))
        return str(path)

    def open_path(self, path: str) -> bool:
        target = Path(path)
        if not target.is_file():
            return False
        os.startfile(str(target))
        return True


def resolve_web_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "web"
    return Path(__file__).resolve().parent.parent / "web"


def start_local_http_server(web_dir: Path) -> tuple[ThreadingHTTPServer, int]:
    """在随机端口启动本地 HTTP，用于向 WebView 提供网页资源。"""
    if not (web_dir / "index.html").exists():
        raise FileNotFoundError(f"找不到网页入口：{web_dir / 'index.html'}")

    class LocalHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(web_dir), **kwargs)

        def log_message(self, format, *args):
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def build_entry_url(port: int, host: str, ws_port: int) -> str:
    query = urlencode({"server": host, "ws_port": ws_port, "desktop": "1"})
    return f"http://127.0.0.1:{port}/index.html?{query}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="校园即时通信桌面客户端")
    parser.add_argument("--host", default=DEFAULT_HOST, help="服务器 IP 或主机名，默认 127.0.0.1")
    parser.add_argument("--ws-port", type=int, default=DEFAULT_WS_PORT, help="WebSocket 端口，默认 9011")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    web_dir = resolve_web_dir()
    httpd, local_port = start_local_http_server(web_dir)
    entry_url = build_entry_url(local_port, args.host.strip(), args.ws_port)

    window = webview.create_window(
        WINDOW_TITLE,
        url=entry_url,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        min_size=(900, 600),
        text_select=True,
        js_api=DesktopApi(),
    )
    try:
        webview.start(debug=False)
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
