"""回归：状态提示不能撒谎——解析成功不等于开始下载。

真实事故（2026-12-10，用户实测）：
  用户贴了一个百度分享，里面有 5 个 3~4GB 的 rar 分卷。
  解析成功了（5 个文件都列出来了），但每个文件取直链都失败
  （百度不对 >50MB 的文件签发直链），于是：
    - Ghost Downloader 任务列表是空的（一个都没提交）
    - Download Helper 界面却显示「正在下载 5 个文件」
  用户等了半天，什么也没下下来。

根因：_handle_share_interactive 把所有进展 print 到控制台，
而托盘是 windowed exe，根本没有控制台。界面因此永远停在
初始状态（或上一次的文案），失败完全不可见。

这条测试守的是：状态必须跟着真实结果收敛，
「解析到 N 个文件」绝不能显示成「正在下载 N 个文件」。
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile  # noqa: E402

os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))

import argparse  # noqa: E402

from dlhelper import cli, flow  # noqa: E402


def _fake_args(tmp_path):
    return argparse.Namespace(
        ledger=str(tmp_path / "ledger.json"),
        retries=0,
        interval=0.1,
        no_wait=True,
        folder=str(tmp_path / "out"),
        cli=True,
    )


class _FakeFile:
    def __init__(self, name, size=3 * 1024**3):
        self.name = name
        self.size = size
        self.size_text = "3.00GB"
        self.fid = "fid-" + name
        self.fid_token = ""
        self.path = ("",)
        self.parent_path = ""
        self.is_dir = False


class _FakeTree:
    def __init__(self, files):
        self.files = files
        self.total_size = sum(f.size for f in files)
        self.folders_scanned = 0
        self.info = type("I", (), {"title": "Stellaris", "share_url": "u"})()


class TestStatusNeverLiesAboutDownloading:
    def _run(self, monkeypatch, tmp_path, summary, files=None):
        """跑一遍 _handle_share_interactive，返回它报给界面的所有状态。"""
        files = files or [_FakeFile("Stellaris.part01.rar")]
        statuses: list[str] = []

        monkeypatch.setattr(
            flow, "parse_share_only", lambda *a, **k: _FakeTree(files)
        )
        monkeypatch.setattr(
            flow,
            "download_tree",
            lambda *a, **k: {"summary": summary, "events": ["✗ 失败：百度未签发直链"]},
        )

        ref = type("R", (), {"url": "https://pan.baidu.com/s/1abcdefg", "password": "rh5v", "key": "x"})()
        flow._handle_share_interactive(
            ref,
            _fake_args(tmp_path),
            # 重构后 choose 是注入的，不再靠 monkeypatch cli._choose_files
            choose=lambda tree, folder: (files, folder),
            on_status=statuses.append,
        )
        return statuses

    def test_all_failed_never_says_downloading(self, monkeypatch, tmp_path):
        """5 个文件全部提交失败时，不能出现「正在下载」。"""
        files = [_FakeFile(f"Stellaris.part0{i}.rar") for i in range(1, 6)]
        statuses = self._run(monkeypatch, tmp_path, {"failed": 5}, files)

        joined = " | ".join(statuses)
        assert statuses, "on_status 一次都没被调用，界面拿不到任何进展"
        assert not any("正在下载" in s for s in statuses), (
            f"全部失败却报「正在下载」：{joined}"
        )
        assert any("失败" in s for s in statuses), f"失败时状态里没有「失败」：{joined}"
        assert any(
            "未签发直链" in s or "没" in s for s in statuses
        ), f"状态里没有告诉用户为什么失败：{joined}"

    def test_parse_success_is_reported_as_parsed_not_downloading(self, monkeypatch, tmp_path):
        """解析完成的那一刻只能说是「解析」，此时一个文件都没提交。"""
        seen_before_download: list[str] = []
        files = [_FakeFile("a.rar")]

        monkeypatch.setattr(flow, "parse_share_only", lambda *a, **k: _FakeTree(files))

        def fake_download(*a, **k):
            seen_before_download.extend(statuses)
            return {"summary": {"pending": 1}, "events": ["→ a.rar"]}

        statuses: list[str] = []
        monkeypatch.setattr(flow, "download_tree", fake_download)

        ref = type("R", (), {"url": "https://pan.quark.cn/s/abc123", "password": "", "key": "abc123"})()
        flow._handle_share_interactive(
            ref,
            _fake_args(tmp_path),
            choose=lambda tree, folder: (files, folder),
            on_status=statuses.append,
        )

        joined = " | ".join(seen_before_download)
        assert any("已解析" in s for s in seen_before_download), (
            f"解析完成后应报「已解析」，实际：{joined}"
        )
        assert not any("正在下载" in s for s in seen_before_download), (
            f"还没提交任何文件就报「正在下载」：{joined}"
        )

    def test_pending_is_reported_as_downloading(self, monkeypatch, tmp_path):
        """真的提交成功了，才可以说「正在下载」。"""
        statuses = self._run(monkeypatch, tmp_path, {"pending": 1}, [_FakeFile("a.rar")])
        assert any("正在下载" in s for s in statuses), (
            f"确实提交到下载器了，状态却没报「正在下载」：{statuses}"
        )

    def test_parse_failure_is_surfaced(self, monkeypatch, tmp_path):
        """解析阶段就失败（提取码错/分享失效）也要让界面看见。"""
        from dlhelper.errors import QuarkError

        statuses: list[str] = []

        def boom(*a, **k):
            raise QuarkError("提取码错误")

        monkeypatch.setattr(flow, "parse_share_only", boom)
        ref = type("R", (), {"url": "https://pan.quark.cn/s/abc123", "password": "x", "key": "abc123"})()
        flow._handle_share_interactive(ref, _fake_args(tmp_path), on_status=statuses.append)

        assert any("解析失败" in s for s in statuses), (
            f"解析失败没有报给界面，用户只会看到卡住：{statuses}"
        )
