"""使用 PyInstaller 打包服务端与桌面客户端为 Windows 可执行程序。

生成产物（默认在项目根目录 dist/）：
  - campus-server.exe  聊天服务端（HTTP 9010 + WebSocket 9011）
  - campus-client.exe  桌面客户端（pywebview + 内置网页 UI）

用法：
  uv run python build.py
  uv run python build.py --server-only
  uv run python build.py --client-only
"""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC_WEB = ROOT / "src" / "web"
SERVER_ENTRY = ROOT / "src" / "server" / "web_server.py"
CLIENT_ENTRY = ROOT / "src" / "client" / "client.py"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
DATA_SEP = ";" if sys.platform == "win32" else ":"


def run_pyinstaller(name: str, entry: Path, windowed: bool, work_subdir: str) -> None:
    try:
        import PyInstaller.__main__
    except ImportError as exc:
        raise SystemExit("请先安装 PyInstaller：uv add --dev pyinstaller") from exc

    if not SRC_WEB.exists():
        raise SystemExit(f"找不到网页资源目录：{SRC_WEB}")

    args = [
        str(entry),
        f"--name={name}",
        "--onefile",
        f"--distpath={DIST_DIR}",
        f"--workpath={BUILD_DIR / work_subdir}",
        f"--specpath={BUILD_DIR}",
        f"--add-data={SRC_WEB}{DATA_SEP}web",
        "--noconfirm",
        "--clean",
    ]
    if windowed:
        args.append("--windowed")
    else:
        args.append("--console")

    if name == "campus-client":
        args.extend(
            [
                "--hidden-import=webview",
                "--hidden-import=clr_loader",
                "--hidden-import=pythonnet",
            ]
        )

    print(f"\n>>> 正在打包 {name} ...")
    PyInstaller.__main__.run(args)


def main() -> None:
    parser = argparse.ArgumentParser(description="打包校园即时通信系统")
    parser.add_argument("--server-only", action="store_true", help="仅打包服务端")
    parser.add_argument("--client-only", action="store_true", help="仅打包客户端")
    args = parser.parse_args()

    build_server = not args.client_only
    build_client = not args.server_only

    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR, ignore_errors=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    if build_server:
        run_pyinstaller("campus-server", SERVER_ENTRY, windowed=False, work_subdir="server")
    if build_client:
        run_pyinstaller("campus-client", CLIENT_ENTRY, windowed=True, work_subdir="client")

    print("\n打包完成，可执行文件位于：")
    print(f"  {DIST_DIR.resolve()}")
    if build_server:
        print("  - campus-server.exe  （先运行服务端）")
    if build_client:
        print("  - campus-client.exe  （桌面客户端，可多开）")
    print("\n使用说明：")
    print("  1. 双击 campus-server.exe 启动服务端")
    print("  2. 双击 campus-client.exe 打开客户端（默认连接 127.0.0.1:9011）")
    print("  3. 局域网连接：客户端服务器地址填服务端电脑的局域网 IP")


if __name__ == "__main__":
    main()
