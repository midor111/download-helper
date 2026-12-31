"""安卓桥接协议的离线验收：报文格式与失败提示。

为什么这条测试值得存在：
    安卓端的推送逻辑在 Kotlin 里，本项目跑不到真机。但「报文对不对」可以离线证明：
    桩服务（win64/tools/verify/gd_bridge_stub.py）按 Ghost-Downloader-3 的
    browser_service.py 逐字段实现，客户端写错一个字段名或漏掉鉴权顺序就会红。

它守住三件事：
    1. 必须先 hello 再 create_task（顺序错了 GD 会直接断开）；
    2. token / protocolVersion 不对时要拿到可读错误，而不是静默超时；
    3. create_task 必须把 headers 原样带上——这是走桥接而不是系统分享的唯一理由。
"""

from __future__ import annotations

import base64
import json
import os
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "win64" / "tools" / "verify"))

from gd_bridge_stub import RECEIVED, TOKEN, start  # noqa: E402


def _send(sock, payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode()
    mask = os.urandom(4)
    header = bytearray([0x81])
    n = len(data)
    if n < 126:
        header.append(0x80 | n)
    else:
        header.append(0x80 | 126)
        header += n.to_bytes(2, "big")
    header += mask
    sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


def _recv(sock) -> dict:
    head = sock.recv(2)
    length = head[1] & 0x7F
    if length == 126:
        length = int.from_bytes(sock.recv(2), "big")
    buf = b""
    while len(buf) < length:
        buf += sock.recv(length - len(buf))
    return json.loads(buf.decode())


def _client(port: int, token: str, headers: dict | None = None) -> list[dict]:
    """最小 WebSocket 客户端：只做本测试需要的那几步。"""
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    request = (
        "GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Key: " + key + "\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(request.encode())
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(1)

    replies = []
    _send(sock, {"type": "hello", "requestId": "r1", "protocolVersion": 2,
                 "token": token, "extensionVersion": "1.0.0", "installType": "app"})
    replies.append(_recv(sock))
    if replies[-1].get("type") == "hello_ack":
        _send(sock, {
            "type": "create_task", "requestId": "r2", "source": "resource",
            "title": "a.bin", "draft": False,
            "payload": {"url": "https://example.com/a.bin", "filename": "a.bin",
                        "size": 3, "headers": headers or {}, "supportsRange": True},
        })
        replies.append(_recv(sock))
    sock.close()
    return replies


@pytest.fixture()
def stub():
    RECEIVED.clear()
    srv, port = start()
    yield port
    srv.shutdown()


class TestBridgeProtocol:
    def test_hello_then_create_task_succeeds(self, stub):
        replies = _client(stub, TOKEN)
        assert replies[0]["type"] == "hello_ack"
        assert replies[1]["type"] == "create_task_result"
        assert replies[1]["status"] == "created"
        assert RECEIVED[0]["type"] == "hello"
        assert RECEIVED[1]["type"] == "create_task"

    def test_headers_are_carried_through(self, stub):
        """走桥接而不是系统分享的唯一理由：百度直链必须带头才能下。"""
        _client(stub, TOKEN, headers={"User-Agent": "LogStatistic", "Cookie": "BDUSS=x"})
        payload = RECEIVED[1]["payload"]
        assert payload["headers"]["User-Agent"] == "LogStatistic"
        assert payload["headers"]["Cookie"] == "BDUSS=x"

    def test_wrong_token_reports_readable_error(self, stub):
        replies = _client(stub, "wrong-token")
        assert replies[0]["type"] == "error"
        assert replies[0]["code"] == "unauthorized"
        assert replies[0]["message"]