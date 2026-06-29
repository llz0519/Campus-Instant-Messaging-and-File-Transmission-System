"""为测试提供源码导入路径。

将 ``src/server`` 加入模块搜索路径，使测试可以直接 ``import web_server``。
"""
import sys
from pathlib import Path

SRC_SERVER = Path(__file__).resolve().parents[1] / "src" / "server"
if str(SRC_SERVER) not in sys.path:
    sys.path.insert(0, str(SRC_SERVER))
