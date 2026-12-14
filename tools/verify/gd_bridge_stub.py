"""Ghost Downloader 浏览器桥接的本地桩服务（用于无真机时验证报文格式）。

为什么需要它：
    安卓端推送走 `create_task` 报文，而协议官方文档没公开。没有真机时，
    「报文对不对」这件事唯一能验证的办法，就是照 GD 的真实实现起一个桩：
    字段名、必填项、鉴权顺序都按 browser_service.py 来，错一个就应当失败。

协议的每一处都对应 Ghost-Downloader-3 的源码行：
    PROTOCOL_VERSION = 2
    MessageType: hello / hello_ack / pair_request / pair_result
                 create_task / create_task_result
    _onHello:   protocolVersion 必须 == 2，token 必须匹配，否则 error + close
    _onCreateTask: 需要 requestId 与 payload(dict)；source 默认 resource；
                   payload.headers 会被原样收下（toResourceTaskOptions）

刻意做成独立脚本（不 import dlhelper）：桩服务是「外部系统」的替身，
如果它复用被测代码，测出来的就只是自己和自己一致。
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

TOKEN = "test-token-123"
PROTOCOL_VERSION = 2

#: 桩收到的东西，供测试断言。
RECEIVED: list[dict] = []


def _frame(payload: dict) -> bytes:
    data = json.dumps(payload, ensure_ascii=False).encode()
    header = bytearray([0x81])
    n = len(data)
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header += n.to_bytes(2, "big")
    else:
        header.append(127)
        header += n.to_bytes(8, "big")
    return bytes(header) + data


def _read_frame(rfile) -> dict | None:
    b1 = rfile.read(1)
    if not b1:
        return None
    b2 = rfile.read(1)
    if not b2:
        return None
    length = b2[0] & 0x7F
    if length == 126:
        length = int.from_bytes(rfile.read(2), "big")
    elif length == 127:
        length = int.from_bytes(rfile.read(8), "big")
    mask = rfile.read(4)
    payload = rfile.read(length)
    unmasked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    try:
        return json.loads(unmasked.decode())
    except (ValueError, UnicodeDecodeError):
        return None


class StubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # 静音：测试输出只留断言结果
        pass

    def do_GET(self):
        key = self.headers.get("Sec-WebSocket-Key")
        if not key:
            self.send_error(400)
            return
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", key)  # 桩不校验握手签名
        self.end_headers()
        self.wfile.flush()
        self._loop()

    def _send(self, payload: dict) -> None:
        self.wfile.write(_frame(payload))
        self.wfile.flush()

    def _loop(self) -> None:
        authenticated = False
        while True:
            msg = _read_frame(self.rfile)
            if msg is None:
                return
            RECEIVED.append(msg)
            kind = msg.get("type")

            if kind == "hello":
                # 与 _onHello 同序：先版本，再 token。
                if msg.get("protocolVersion") != PROTOCOL_VERSION:
                    self._send({"type": "error", "message": "协议版本不匹配",
                                "code": "protocol_mismatch"})
                    return
                if msg.get("token") != TOKEN:
                    self._send({"type": "error", "message": "配对令牌无效",
                                "code": "unauthorized"})
                    return
                authenticated = True
                self._send({"type": "hello_ack", "protocolVersion": PROTOCOL_VERSION,
                            "appVersion": "stub", "capabilities": {"taskSnapshots": True}})

            elif kind == "create_task":
                if not authenticated:
                    self._send({"type": "error", "message": "请先完成握手认证",
                                "code": "unauthorized"})
                    return
                request_id = msg.get("requestId") or ""
                payload = msg.get("payload")
                if not request_id or not isinstance(payload, dict):
                    self._send({"type": "error", "message": "无效的请求"})
                    return
                if not isinstance(payload.get("url"), str) or not payload.get("url"):
                    self._send({"type": "create_task_result", "requestId": request_id,
                                "status": "rejected", "message": "payload.url 缺失"})
                    continue
                self._send({"type": "create_task_result", "requestId": request_id,
                            "status": "created", "taskId": f"t{len(RECEIVED)}"})
            else:
                self._send({"type": "error", "message": "未知的消息类型"})


def start(port: int = 0) -> tuple[HTTPServer, int]:
    """起桩服务，返回 (server, 实际端口)。port=0 时由系统分配。"""
    server = HTTPServer(("127.0.0.1", port), StubHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


if __name__ == "__main__":
    srv, p = start(int(sys.argv[1]) if len(sys.argv) > 1 else 14370)
    print(f"stub listening on 127.0.0.1:{p}, token={TOKEN}")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()