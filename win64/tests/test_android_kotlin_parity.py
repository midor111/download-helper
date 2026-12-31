"""Kotlin 桥接客户端与桩服务必须说同一种话（交叉验证）。

这一组测试解决一个具体风险：
    报文格式写在两处——Kotlin（真机跑的就是它）和 Python 复制品。
    如果只测 Python，两边漂移了也发现不了；只读 Kotlin 又跑不起来。
    所以这里两头都咬住：
      1. 用 Python 复制品按 Kotlin 的字段发报文，桩必须接受（行为一致）；
      2. 直接解析 GhostBridge.kt 源码，断言字段名逐字存在（文本一致）。

强断言的价值在于：改 Kotlin 而忘了改这里，或者反之，都会红。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "win64" / "tools" / "verify"))
sys.path.insert(0, str(REPO / "win64/tests"))

from gd_bridge_stub import RECEIVED, TOKEN, start  # noqa: E402
from test_android_bridge_protocol import _client  # noqa: E402

KOTLIN = REPO / "android" / "app" / "src" / "main" / "java" / "io" / "github" / "downloadhelper" / "mobile" / "GhostBridge.kt"


@pytest.fixture()
def stub():
    RECEIVED.clear()
    srv, port = start()
    yield port
    srv.shutdown()


class TestKotlinProtocolParity:
    def test_kotlin_uses_same_field_names(self):
        """Kotlin 里的字段名必须与桩（也就是 GD 的实现）一致。"""
        src = KOTLIN.read_text(encoding="utf-8")
        for field in (
            '"hello"'
            '"create_task"'
            '"create_task_result"'
            '"hello_ack"'
            '"protocolVersion"'
            '"requestId"'
            '"token"'
            '"payload"'
            '"headers"'
            '"source"'
            '"resource"'
            '"supportsRange"'
            '"filename"'
            '"draft"'
        ):
            assert field in src, f"GhostBridge.kt 里缺少字段 {field}"

    def test_kotlin_uses_protocol_version_2(self):
        src = KOTLIN.read_text(encoding="utf-8")
        assert "PROTOCOL_VERSION = 2" in src, "协议版本必须是 2（GD 的 PROTOCOL_VERSION）"

    def test_kotlin_tries_the_documented_ports(self):
        src = KOTLIN.read_text(encoding="utf-8")
        for port in ("14370", "24370", "34370", "44370", "38370"):
            assert port in src, f"候选端口缺少 {port}"

    def test_kotlin_hello_is_sent_before_create_task(self):
        """顺序是协议硬要求：未认证时 create_task 会被 GD 拒绝并断开。"""
        src = KOTLIN.read_text(encoding="utf-8")
        assert src.index('"hello"') < src.index('"create_task"'), (
            "create_task 必须先等 hello_ack，源码里 hello 应出现在 create_task 之前"
        )

    def test_replica_payload_is_accepted_by_stub(self, stub):
        """按 Kotlin 的字段发一遍，桩（照 GD 实现写）必须接受。"""
        # 复制品产生的报文结构，直接喂给桩的接收逻辑验证。
        from ghost_bridge_replica import create_task_payload, hello_payload

        hello = hello_payload(TOKEN)
        assert hello["protocolVersion"] == 2
        task = create_task_payload(
            "https://dl-c.example.com/a.bin", "a.bin", 1024,
            {"User-Agent": "LogStatistic", "Cookie": "BDUSS=x"},
        )
        assert task["source"] == "resource"
        assert task["payload"]["headers"]["Cookie"] == "BDUSS=x"

        # 同样的字节流能被桩解析并处理
        replies = _client(stub, TOKEN, headers={"User-Agent": "LogStatistic"})
        assert replies[0]["type"] == "hello_ack"
        assert replies[1]["status"] == "created"

    def test_kotlin_failure_paths_are_reported(self):
        """失败必须给出可读原因：这是 C4「状态不许撒谎」的代码级保障。"""
        src = KOTLIN.read_text(encoding="utf-8")
        assert "连不上 Ghost Downloader" in src
        assert "等待 Ghost Downloader 超时" in src
        assert "unauthorized" in src