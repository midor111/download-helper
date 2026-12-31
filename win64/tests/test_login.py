"""回归：login 命令要能安全配置百度登录态。

背景（2026-12-10）：普通用户配 BDUSS/STOKEN 要自己开环境变量面板手敲一长串，
门槛太高。login 命令收值、验证、写入，一步到位。

三个真实踩过的坑：
1. 验证时用 BaiduClient("1") 会先在 parse_share_link 里炸掉，
   因为构造器要求真实分享链接形态——必须给占位链接。
2. 非交互环境（脚本/CI）下 input() 抛 EOFError，整个命令崩掉。
3. **测试会污染真实系统**（2026-12-11 发现）：`cmd_login` 成功路径调用
   `save_baidu_login()`，它用 `subprocess.run(["setx", ...])` 把值写进
   **用户级持久环境变量**。跑一次测试，开发机的 `DLHELPER_BAIDU_BDUSS`
   就永久变成 `fakebduss`，之后 `test_baidu` 的匿名 Cookie 用例会误判失败。
   本文件用 autouse fixture 把「写系统」这件事彻底封死。
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))

from pathlib import Path  # noqa: E402

import argparse  # noqa: E402

import pytest  # noqa: E402

from dlhelper import cli  # noqa: E402
from dlhelper import credential_store  # noqa: E402


def _args(bduss="", stoken=""):
    return argparse.Namespace(bduss=bduss, stoken=stoken)


@pytest.fixture(autouse=True)
def _never_touch_real_env(monkeypatch):
    """拦死一切「写用户级环境变量」的路径。

    真实事故（2026-12-11）：`test_no_eoferror_when_stdin_is_not_tty` 传了
    `bduss="fakebduss"`，走完成功路径后调 `setx`，把开发机的
    `DLHELPER_BAIDU_BDUSS` 永久改成 `fakebduss`。
    表现是另一个文件（`test_baidu.py`）莫名失败，且清临时目录也修不好——
    因为污染在**注册表里的用户环境变量**，不在任何测试可见的目录里。

    这里同时拦两层：
      1. `subprocess.run` —— 挡住 setx 真的执行
      2. `credential_store` 的两个写函数 —— 挡住 os.environ 被改
    """
    written: list[tuple[str, str]] = []

    def fake_run(args, *a, **k):
        written.append(tuple(args))
        class _R:
            returncode = 0
            stdout = b""
            stderr = b""
        return _R()

    monkeypatch.setattr(credential_store.subprocess, "run", fake_run)
    monkeypatch.setattr(
        credential_store,
        "save_baidu_login",
        lambda bduss, stoken: (True, "已写入（测试替身，不落系统）"),
    )
    monkeypatch.setattr(
        credential_store,
        "clear_baidu_login",
        lambda: (True, "已清除（测试替身，不落系统）"),
    )
    # 验证登录态需要联网，测试里一律当成功，避免用例依赖网络
    monkeypatch.setattr(
        credential_store,
        "verify_baidu_login",
        lambda bduss, stoken: (True, "登录态完整（测试替身）"),
    )
    yield written


class TestLoginRejectsIncompleteInput:
    def test_empty_input_is_rejected(self, monkeypatch):
        """两个值都空时不能写入，直接返回非 0。"""
        monkeypatch.setattr("builtins.input", lambda *a, **k: "")
        monkeypatch.setattr(cli.sys, "stdin", None)
        code = cli.cmd_login(_args())
        assert code != 0, "空输入却返回成功"

    def test_only_bduss_is_rejected(self, monkeypatch):
        """只给 BDUSS 不给 STOKEN 不能写入：转存与取链都缺 STOKEN。"""
        monkeypatch.setattr("builtins.input", lambda *a, **k: "")
        monkeypatch.setattr(cli.sys, "stdin", None)
        code = cli.cmd_login(_args(bduss="somebduss"))
        assert code != 0, "只给 BDUSS 却接受了"

    def test_garbage_without_marker_is_rejected(self, monkeypatch):
        """粘贴内容里找不到 BDUSS/STOKEN 标记时要拒绝。"""
        monkeypatch.setattr(cli.sys, "stdin", None)
        # 传入不含 BDUSS= 的值，_normalize_bduss 会原样返回，
        # 但 STOKEN 缺失仍应拦住
        code = cli.cmd_login(_args(bduss="abc", stoken=""))
        assert code != 0


class TestLoginNormalizesCookieString:
    def test_accepts_full_cookie_string(self, monkeypatch):
        """允许直接粘整段 Cookie，客户端自己截取 BDUSS= 之后的部分。"""
        from dlhelper.baidu import _normalize_bduss, _normalize_cookie_value

        raw = "BAIDUID=xyz; BDUSS=THE_BDUSS_VALUE; STOKEN=THE_STOKEN"
        assert _normalize_bduss(raw) == "THE_BDUSS_VALUE"
        assert _normalize_cookie_value(raw, "STOKEN") == "THE_STOKEN"


class TestLoginDoesNotCrashInNonInteractive:
    def test_no_eoferror_when_stdin_is_not_tty(self, monkeypatch):
        """脚本/CI 里没有 stdin，不能崩在 input() 上。"""
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise EOFError("no stdin")

        monkeypatch.setattr("builtins.input", boom)
        # 模拟非 tty
        class FakeStdin:
            @staticmethod
            def isatty():
                return False

        monkeypatch.setattr(cli.sys, "stdin", FakeStdin())
        # 不该抛异常；返回值随便，关键是别崩
        try:
            cli.cmd_login(_args(bduss="fakebduss", stoken="fakestoken"))
        except EOFError:
            raise AssertionError("非交互环境下崩在 input() 上了")


class TestLoginNeverWritesRealEnvironment:
    """锁死「跑测试不能改开发机的持久环境变量」。

    这条测试存在的唯一原因就是上面那次事故：测试跑完，
    开发机注册表里的 `DLHELPER_BAIDU_BDUSS` 被改成了 `fakebduss`，
    而症状出现在**另一个文件**里，排查了很久才定位到 `setx`。
    """

    def test_successful_login_does_not_call_setx(self, monkeypatch, _never_touch_real_env):
        monkeypatch.setattr(cli.sys, "stdin", None)
        cli.cmd_login(_args(bduss="realtest_bduss", stoken="realtest_stoken"))
        setx_calls = [a for a in _never_touch_real_env if a and a[0] == "setx"]
        assert not setx_calls, (
            f"cmd_login 调用了 setx：{setx_calls}。"
            "测试会永久改写开发机的用户环境变量，必须 mock 掉"
        )

    def test_importing_credential_store_has_no_side_effect(self):
        """import 本身不能写任何东西（防止有人在模块级调 setx）。"""
        src = (
            (Path(__file__).resolve().parents[2] / "shared/dlhelper/credential_store.py")
            .read_text(encoding="utf-8")
        )
        for line in src.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if "subprocess.run" in stripped:
                # 只允许出现在函数体内（缩进），不允许模块级
                assert line.startswith((" ", "	")), (
                    f"模块级出现了 subprocess.run：{stripped!r}"
                )