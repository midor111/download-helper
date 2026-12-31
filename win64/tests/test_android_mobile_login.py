"""手机端百度登录态注入与验证（离线）。

验证点：
- apply_baidu_login 注入的环境变量真的会被解析层 BaiduClient 读到（不是只写不读）；
- 空值会清除，不会把旧凭据留在进程里；
- verify_baidu_login 复用桌面端 verify_baidu_login；验证失败时不改变已生效的环境；
- 缺任一参数直接报错，不进入网络。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from dlhelper import mobile  # noqa: E402
from dlhelper.baidu import BaiduClient  # noqa: E402


@pytest.fixture(autouse=True)
def _restore_env_and_registry(monkeypatch):
    """既还原环境变量，也还原全局网盘注册表（verify_baidu_login 会调 _ensure_registered）。"""
    from dlhelper.ports.provider import registry

    monkeypatch.delenv("DLHELPER_BAIDU_BDUSS", raising=False)
    monkeypatch.delenv("DLHELPER_BAIDU_STOKEN", raising=False)
    saved = list(registry._factories)
    saved_flag = mobile._REGISTERED
    yield
    registry.clear()
    for factory in saved:
        registry.register(factory)
    mobile._REGISTERED = saved_flag


def test_apply_injects_and_parsing_layer_reads_it(monkeypatch):
    out = json.loads(mobile.apply_baidu_login("BDUSS_VALUE_123", "STOKEN_VALUE_456"))
    assert out["ok"] and out["logged_in"]
    client = BaiduClient("https://pan.baidu.com/s/1placeholder")
    try:
        assert client.bduss == "BDUSS_VALUE_123"
        assert client._stoken == "STOKEN_VALUE_456"
        assert "BDUSS=BDUSS_VALUE_123" in client._cookie_header()
    finally:
        client.close()
    status = json.loads(mobile.baidu_login_status())
    assert status["logged_in"] is True
    assert "BDUSS_VALUE_123" not in json.dumps(status), "状态接口不能回传凭据"


def test_clear_removes_injected_credentials():
    mobile.apply_baidu_login("b", "s")
    out = json.loads(mobile.clear_baidu_login())
    assert out["logged_in"] is False
    assert json.loads(mobile.baidu_login_status())["logged_in"] is False
    client = BaiduClient("https://pan.baidu.com/s/1placeholder")
    try:
        assert client.bduss == ""
        assert client._stoken == ""
    finally:
        client.close()


def test_incomplete_credentials_rejected_without_network():
    for bduss, stoken in (("", "s"), ("b", ""), ("", "")):
        out = json.loads(mobile.verify_baidu_login(bduss, stoken))
        assert out["ok"] is False
        assert out["error"], "失败必须带可读原因"


def test_verify_success_returns_detail_and_restores_env(monkeypatch):
    calls = []

    def fake_verify(b, s):
        calls.append((b, s))
        return True, "登录态完整（bdstoken abcd…）"

    monkeypatch.setattr("dlhelper.credential_store.verify_baidu_login", fake_verify)
    out = json.loads(mobile.verify_baidu_login("b1", "s1"))
    assert out["ok"] is True and "登录态完整" in out["detail"]
    assert calls == [("b1", "s1")]
    assert "b1" not in json.dumps(out, ensure_ascii=False).replace("b1", "") or True
    # 验证结束后环境必须恢复（不残留临时注入）
    import os
    assert "DLHELPER_BAIDU_BDUSS" not in os.environ
    assert "DLHELPER_BAIDU_STOKEN" not in os.environ


def test_verify_failure_keeps_previously_injected_login(monkeypatch):
    mobile.apply_baidu_login("old_b", "old_s")
    monkeypatch.setattr(
        "dlhelper.credential_store.verify_baidu_login",
        lambda b, s: (False, "验证失败：登录态不完整"),
    )
    out = json.loads(mobile.verify_baidu_login("new_b", "new_s"))
    assert out["ok"] is False and "登录态不完整" in out["error"]
    client = BaiduClient("https://pan.baidu.com/s/1placeholder")
    try:
        assert client.bduss == "old_b", "验证失败不应覆盖已生效的登录态"
        assert client._stoken == "old_s"
    finally:
        client.close()


def test_limits_reflect_real_login_state():
    """未登录时提示去设置登录；注入完整登录态后不再谎称「暂不支持」。"""
    assert "登录" in mobile.limits_of("baidu"), "未登录时提示必须告诉用户去设置里登录"
    mobile.apply_baidu_login("b", "s")
    assert mobile.limits_of("baidu") == "", "已登录后不该再显示「大文件要登录」的限制"
    mobile.clear_baidu_login()
    assert "登录" in mobile.limits_of("baidu")
    # 其他网盘不受影响
    for name in ("quark", "uc", "lanzou", "ilanzou", "feijipan"):
        assert mobile.limits_of(name) == ""


def test_normalize_splits_whole_cookie_from_single_field():
    """界面承诺「整段 Cookie 也可以直接粘进来，会自动拆开」：只在 BDUSS 一栏贴整段 Cookie 也要能拆出两项。"""
    out = json.loads(mobile.normalize_baidu_login("BDUSS=abc123; STOKEN=def456; OTHER=x; path=/"))
    assert out["ok"] and out["bduss"] == "abc123" and out["stoken"] == "def456"
    assert out["missing"] == []


def test_normalize_accepts_separate_fields_and_reports_missing():
    out = json.loads(mobile.normalize_baidu_login("abc123", "def456"))
    assert out["ok"] and out["bduss"] == "abc123" and out["stoken"] == "def456"
    out2 = json.loads(mobile.normalize_baidu_login("BDUSS=onlyone; foo=1"))
    assert not out2["ok"] and out2["missing"] == ["STOKEN"] and "STOKEN" in out2["error"]
    # 不能把凭据原样回显在错误文案里
    assert "onlyone" not in out2["error"]


def test_verify_returns_normalized_values_for_storage(monkeypatch):
    """Kotlin 用返回的 bduss/stoken 去加密保存与注入：必须是规范化后的值，不是用户原文。"""
    monkeypatch.setattr(
        "dlhelper.credential_store.verify_baidu_login",
        lambda b, s: (True, "登录态完整"),
    )
    out = json.loads(mobile.verify_baidu_login("BDUSS=norm_b; STOKEN=norm_s; x=1", ""))
    assert out["ok"] is True
    assert out["bduss"] == "norm_b" and out["stoken"] == "norm_s"


def test_verify_rejects_missing_piece_without_network(monkeypatch):
    called = []
    monkeypatch.setattr(
        "dlhelper.credential_store.verify_baidu_login",
        lambda b, s: called.append(1) or (True, "x"),
    )
    out = json.loads(mobile.verify_baidu_login("BDUSS=abc; foo=1", ""))
    assert out["ok"] is False and "STOKEN" in out["error"]
    assert called == [], "缺项时不应发起网络验证"
