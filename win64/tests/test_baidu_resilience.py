"""回归：下载失败的真实原因必须可读、可追踪，修复必须真正生效。

来自 2026-12-17 用户实测（修复的根因）：
- 托盘 exe 是 console 子系统，GUI 模式先 FreeConsole() 脱离控制台；
  之后 ghd._run 里 subprocess.run(capture_output=True) 不指定 stdin，
  在冻结包里抛 [WinError 50] 不支持该请求，所有网盘的下载都在提交前失败，
  Ghost Downloader 完全收不到任务；源码/命令行模式正常。
  修复：stdin=subprocess.DEVNULL，OSError 包成带原因的 GhdError。
- 失败汇总原先只在日志写“下载结束: {'failed': 5}”，界面回到“就绪”，
  原因被吞掉。修复：托盘用 result['events'] 的真实原因写日志/通知/状态。
- 百度失效分享 wxlist 回 errno=-130、errtype=0、data 无文件，旧代码报成
  “BaiduApiError -> errno=-130 message=”，界面看不出是链接失效。
"""

from __future__ import annotations

import pathlib

import pytest

from dlhelper.baidu import BaiduClient
from dlhelper.errors import (
    BaiduApiError,
    BaiduShareExpiredError,
    QuarkApiError,
)


class TestDeadShareClassification:
    """百度失效/取消的分享必须归类为“已失效”，不能是笼统的接口错误。"""

    def test_errno_minus_130_empty_data_is_expired(self) -> None:
        payload = {
            "errno": "-130",
            "errtype": "0",
            "data": {"title": "", "fileNums": 0, "list": [], "seckey": "x", "shareid": "1", "uk": "2"},
        }
        with pytest.raises(BaiduShareExpiredError) as info:
            BaiduClient._raise_for_payload("u", payload)
        assert "失效" in str(info.value) or "取消" in str(info.value)

    def test_errno_minus_130_empty_data_without_errtype_is_expired(self) -> None:
        with pytest.raises(BaiduShareExpiredError):
            BaiduClient._raise_for_payload("u", {"errno": "-130", "data": {"title": "", "fileNums": 0, "list": []}})

    def test_valid_wxlist_with_errno_minus_130_still_works(self) -> None:
        """errno=-130 但 data 有标题/文件时，应兼容而不是误判失效。"""
        payload = {
            "errno": "-130",
            "errtype": "0",
            "data": {"title": "abc", "fileNums": 1, "list": [{"server_filename": "a.txt"}], "seckey": "s"},
        }
        BaiduClient._raise_for_payload("u", payload)

    def test_errno_minus_130_without_data_is_expired(self) -> None:
        with pytest.raises(BaiduShareExpiredError):
            BaiduClient._raise_for_payload("u", {"errno": -130})

    def test_wxlist_returns_data_despite_minus_130(self, monkeypatch) -> None:
        client = BaiduClient.__new__(BaiduClient)
        object.__setattr__(client, "surl", "1AbCdEf")
        object.__setattr__(client, "password", "abcd")
        object.__setattr__(client, "_randsk", "")
        object.__setattr__(client, "_shareid", "")
        object.__setattr__(client, "_uk", "")
        object.__setattr__(client, "_anon_ready", True)
        object.__setattr__(client, "_anon_cookie", "BAIDUID=anon")
        object.__setattr__(client, "bduss", "")
        object.__setattr__(client, "_stoken", "")
        payload = {
            "errno": -130,
            "errtype": 0,
            "data": {
                "title": "T",
                "list": [{"server_filename": "a.txt", "fs_id": "9", "size": "5", "isdir": "0"}],
                "seckey": "s",
                "shareid": "11",
                "uk": "22",
            },
        }
        object.__setattr__(client, "_request", lambda *a, **k: payload)
        rows = list(client._list_dir("", is_root=True))
        assert rows and rows[0]["server_filename"] == "a.txt"


class TestTrayFailureIsVisible:
    """下载失败时，日志和界面都必须能看到真实原因，不能只剩 failed: 1。"""

    def test_tray_logs_and_reports_failure_reason(self) -> None:
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path.cwd()))
        import tray_main

        title, message = tray_main._download_outcome({
            "summary": {"failed": 2},
            "events": ["✗ a.bin：[WinError 50] 不支持该请求。", "✗ b.bin：[WinError 50] 不支持该请求。"],
        })
        assert title == "下载失败", title
        assert "WinError 50" in message and "失败 2 个" in message, message
        title2, message2 = tray_main._download_outcome({"summary": {"done": 1, "failed": 0}, "events": []})
        assert title2 == "下载完成" and message2 == "成功 1 个，失败 0 个", (title2, message2)
        title3, message3 = tray_main._download_outcome({
            "summary": {"done": 1, "failed": 1},
            "events": ["✗ b.bin：转存文件token校验异常"],
        })
        assert title3 == "部分失败" and "转存文件token校验异常" in message3, (title3, message3)

    def test_flow_failure_hint_surfaces_event_reason(self) -> None:
        from dlhelper.flow import _failure_hint

        hint = _failure_hint({"events": ["✗ a.bin：转存文件token校验异常"]})
        assert "转存文件token校验异常" in hint

    def test_download_tree_keeps_error_events_for_failed_submit(self, tmp_path, monkeypatch) -> None:
        from dlhelper import cli
        from dlhelper.models import FileTree, RemoteFile, ShareInfo

        class FakeClient:
            share_key = "sk"

            def __init__(self, *a, **k):
                pass

            def open(self):
                return self

            def close(self):
                return None

            def adopt_session(self, token):
                pass

            def get_direct_link(self, item):
                raise QuarkApiError("download", 41020, "转存文件token校验异常")

            def download_headers(self, link):
                return {}

        import dlhelper.app.download as app_dl

        monkeypatch.setattr(app_dl, "make_provider", lambda url, pwd="": FakeClient())
        import dlhelper.downloader as dl

        class FakeGhd:
            def __init__(self, *a, **k):
                pass

            def add(self, *a, **k):
                raise AssertionError("不应调用 add")

        monkeypatch.setattr(dl, "GhostDownloader", FakeGhd)
        tree = FileTree(info=ShareInfo(share_key="sk"), files=[])

        class Args:
            ledger = str(tmp_path / "l.json")
            retries = 0
            interval = 0.01
            no_wait = True

        result = cli.download_tree(tree, "share", "", [RemoteFile(fid="f", name="a.bin", size=1)], str(tmp_path), Args)
        assert result["summary"].get("failed") == 1
        assert any("转存文件token校验异常" in line for line in result.get("events", [])), result
        assert "转存文件token校验异常" in cli._failure_hint(result)


class TestGhdSubprocessStdinIsValid:
    """回归：GUI 脱离控制台后，ghd 子进程必须拿到有效的 stdin 句柄。

    2026-12-17 实测：冻结 exe 的 GUI 路径先 FreeConsole()，再 subprocess.run
    不指定 stdin 时抛 [WinError 50] 不支持该请求，托盘所有下载在提交前失败；
    源码运行/命令行模式正常，所以离线测试一直没发现。修复是显式传 stdin=DEVNULL。
    """

    def test_run_passes_stdin_devnull(self, monkeypatch) -> None:
        import subprocess
        import types
        from dlhelper.ghd import GhostDownloader
        from dlhelper import ghd as ghd_mod

        captured = {}

        def fake_run(args, **kwargs):
            captured.update(kwargs)
            return types.SimpleNamespace(
                stdout='{"result": []}', stderr="", returncode=0
            )

        monkeypatch.setattr(subprocess, "run", fake_run)
        exe = object.__new__(type("E", (), {})) if False else None
        class _Exe:
            def exists(self):
                return True
        ghd = GhostDownloader.__new__(GhostDownloader)
        object.__setattr__(ghd, "exe", _Exe())
        object.__setattr__(ghd, "timeout", 30.0)
        ghd._run(["tasks"])
        assert captured.get("stdin") is subprocess.DEVNULL, captured

    def test_launch_oserror_becomes_ghderror(self, monkeypatch) -> None:
        import subprocess
        from dlhelper.ghd import GhostDownloader, GhdError

        def boom(*a, **k):
            raise OSError(50, "不支持该请求。")

        monkeypatch.setattr(subprocess, "run", boom)
        class _Exe:
            def exists(self):
                return True
            name = "ghd.exe"
        ghd = GhostDownloader.__new__(GhostDownloader)
        object.__setattr__(ghd, "exe", _Exe())
        object.__setattr__(ghd, "timeout", 30.0)
        with pytest.raises(GhdError) as info:
            ghd._run(["tasks"])
        assert "WinError 50" in str(info.value) or "不支持该请求" in str(info.value), str(info.value)