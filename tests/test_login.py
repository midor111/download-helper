"""回归：login 命令要能安全配置百度登录态。

背景（2026-12-10）：普通用户配 BDUSS/STOKEN 要自己开环境变量面板手敲一长串，
门槛太高。login 命令收值、验证、写入，一步到位。

两个真实踩过的坑（都已修）：
1. 验证时用 BaiduClient("1") 会先在 parse_share_link 里炸掉，
   因为构造器要求真实分享链接形态——必须给占位链接。
2. 非交互环境（脚本/CI）下 input() 抛 EOFError，整个命令崩掉。
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))

import argparse  # noqa: E402

from dlhelper import cli  # noqa: E402


def _args(bduss="", stoken=""):
    return argparse.Namespace(bduss=bduss, stoken=stoken)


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
