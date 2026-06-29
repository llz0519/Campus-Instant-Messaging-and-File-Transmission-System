"""WebChatServer 纯函数单元测试。

这些测试只覆盖不依赖网络与磁盘副作用的工具方法，
因此通过 ``object.__new__`` 构造实例，避免触发存储初始化。
"""
import hashlib

import web_server
from web_server import WebChatServer


def _make_server_without_storage():
    """创建未执行存储初始化的实例，仅用于测试纯逻辑方法。"""
    return object.__new__(WebChatServer)


def test_hash_password_is_sha256_hex():
    password = "campus123"
    expected = hashlib.sha256(password.encode("utf-8")).hexdigest()
    assert WebChatServer._hash_password(password) == expected
    assert len(WebChatServer._hash_password(password)) == 64


def test_hash_password_is_deterministic():
    assert WebChatServer._hash_password("abc") == WebChatServer._hash_password("abc")
    assert WebChatServer._hash_password("abc") != WebChatServer._hash_password("abd")


def test_safe_name_keeps_allowed_chars():
    assert WebChatServer._safe_name("alice_01") == "alice_01"
    assert WebChatServer._safe_name("user-name") == "user-name"


def test_safe_name_replaces_unsafe_chars():
    assert WebChatServer._safe_name("a/b c") == "a_b_c"
    assert WebChatServer._safe_name("../etc") == "___etc"
    assert WebChatServer._safe_name("a@b.c") == "a_b_c"


def test_private_history_path_is_order_independent():
    server = _make_server_without_storage()
    path_ab = server._private_history_path("alice", "bob")
    path_ba = server._private_history_path("bob", "alice")
    assert path_ab == path_ba
    assert path_ab.name == "private_alice_bob.jsonl"
    assert path_ab.parent == web_server.HISTORY_DIR


def test_group_history_path_name():
    server = _make_server_without_storage()
    assert server._group_history_path().name == "group_public.jsonl"
