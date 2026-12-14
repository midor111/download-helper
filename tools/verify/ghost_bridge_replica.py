"""`GhostBridge.kt` 的逐行对照实现（用于无真机时验证报文格式）。

为什么要有一份「复制品」：
    真正跑在手机上的是 Kotlin（android/.../GhostBridge.kt），本项目跑不到真机。
    如果只测 Python 侧的桩和 Python 侧的客户端，测的是「我自己和自己一致」。

    这份文件与 GhostBridge.kt 的一一对应关系：
        hello 报文      <-> onOpen() 里的 JSONObject
        create_task     <-> createTaskPayload()
        失败文案        <-> onFailure / error 分支
    两边的字段必须逐字一致——所以下面的测试会直接读 .kt 源码，
    断言这里用到的每个字段名都真的出现在 Kotlin 里。改一边漏一边就会红。

注意：它**不**替代真机验证。它只能证明「报文按协议写对了」，
不能证明「安卓端 GD 真的在这个端口上监听」。后者见 A4 的未验证项。
"""

from __future__ import annotations

import json
import uuid

PROTOCOL_VERSION = 2


def hello_payload(token: str) -> dict:
    """对应 GhostBridge.kt 的 onOpen()。"""
    return {
        "type": "hello",
        "requestId": str(uuid.uuid4()),
        "protocolVersion": PROTOCOL_VERSION,
        "token": token,
        "extensionVersion": "1.0.0",
        "installType": "app",
    }


def create_task_payload(url: str, name: str, size: int, headers: dict) -> dict:
    """对应 GhostBridge.kt 的 createTaskPayload()。"""
    return {
        "type": "create_task",
        "requestId": str(uuid.uuid4()),
        "source": "resource",
        "title": name,
        "draft": False,
        "payload": {
            "url": url,
            "filename": name,
            "size": size,
            "headers": headers,
            "supportsRange": True,
        },
    }


def dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)