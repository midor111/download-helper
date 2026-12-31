"""回归：托盘下载路径必须能真正跑起来，界面提示不能撒谎。

两条都来自真实故障（2026-11-23）：

1. 托盘点下载后 1 秒内就失败，日志只有一行
   下载失败: name 'Downloader' is not defined。
   原因：cli.py 的各入口都在函数内 import，而 download_tree 漏了，
   模块级也没有这个名字 —— 只有真正走到那条分支才炸，测试没覆盖到。

2. 任务早已结束，主窗口却一直显示「后台有任务在执行」。
   原因：提示只在 set_status 时刷新，而任务结束没有任何事件通知界面。
"""

from __future__ import annotations

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile  # noqa: E402

os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))


def _fake_provider_class(client_factory):
    """把旧的 FakeClient 包成 Provider（重构后 download_tree 走端口，不走 client_factory）。

    为什么要这层包装：`download_tree` 现在通过 `app.download.make_provider`
    拿 provider，不再直接 `new QuarkClient`。测试要注入，就得注入一个
    满足 `Provider` 协议的对象，而不是一个裸 client。
    """

    class FakeProvider:
        name = "fake"

        def __init__(self) -> None:
            self._c = client_factory()

        @property
        def share_key(self):
            return self._c.share_key

        def open(self) -> None:
            self._c.__enter__()

        def close(self) -> None:
            self._c.__exit__()

        def list_files(self):
            return self._c.list_files()

        def get_direct_link(self, item):
            return self._c.get_direct_link(item)

        def download_headers(self, link):
            return self._c.download_headers(link)

        @property
        def session_token(self):
            return getattr(self._c, "stoken", "")

        def adopt_session(self, token):
            # 转发给底层 client 的 adopt_session，不要直接赋 stoken：
            # 有的测试就是靠这个方法的副作用来观察「令牌有没有传下去」
            adopt = getattr(self._c, "adopt_session", None)
            if callable(adopt):
                adopt(token)
            else:
                self._c.stoken = token

    return FakeProvider


class TestDownloadTreeResolvesDownloader:
    """download_tree 必须自己拿得到 Downloader，不能依赖别的函数先 import。"""

    def test_downloader_is_reachable_inside_download_tree(self):
        """download_tree 必须真的能构造出 Downloader。

        重构后 `download_tree` 只是薄转发，真正构造 Downloader 的地方搬到了
        `app/download.py`。这条断言跟着搬——**检查的东西没变**：
        「运行时能拿到 Downloader 这个符号，不是 NameError」。
        原来的事故是函数内漏了 import，模块级也没有，只有真走到那条分支才炸。
        """
        import inspect

        from dlhelper.app import download as app_dl

        source = inspect.getsource(app_dl.download_files)
        assert "Downloader(" in source, "download_files 仍然要构造 Downloader"
        assert "from dlhelper.adapters.download.downloader import Downloader" in source, (
            "download_files 内部必须导入 Downloader，否则运行时 NameError"
        )

    def test_no_nameerror_during_tray_download(self, tmp_path, monkeypatch):
        """真跑一次 download_tree（网络与 ghd 全部打桩），不得抛 NameError。

        这条是核心回归：只检查源码字符串不够，必须让函数真的执行到
        构造 Downloader 的那一行。
        """
        from dlhelper import cli
        from dlhelper.models import FileTree, RemoteFile, ShareInfo

        created = {}

        class FakeClient:
            share_key = "share-key"

            def __init__(self, *a, **kw) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_direct_link(self, item):
                class Link:
                    url = "https://example.invalid/f.bin"
                    expires_in = 3600
                    via = "test"

                return Link()

            def download_headers(self, link):
                return {}

        class FakeGhd:
            def add(self, url, **kw):
                created["url"] = url
                created["name"] = kw.get("name")

                class Task:
                    task_id = "T1"
                    name = kw.get("name") or ""

                return Task()

            def task(self, task_id):
                class T:
                    status = "completed"
                    name = created.get("name") or ""
                    error = None

                return T()

            def remove(self, *a):
                return None

        # 重构后走 Provider 端口：注入点在 app.download.make_provider
        import dlhelper.app.download as app_dl

        monkeypatch.setattr(
            app_dl, "make_provider", lambda url, pwd="": _fake_provider_class(FakeClient)()
        )

        import dlhelper.downloader as dl

        monkeypatch.setattr(dl, "GhostDownloader", FakeGhd)

        tree = FileTree(info=ShareInfo(share_key="share-key"), files=[])
        files = [RemoteFile(fid="f1", name="a.bin", size=3)]

        class Args:
            ledger = str(tmp_path / "ledger.json")
            retries = 0
            interval = 0.01
            no_wait = True

        result = cli.download_tree(tree, "share-url", "", files, str(tmp_path), Args)

        assert "summary" in result
        assert created.get("name") == "a.bin", "必须显式传文件名，否则 ghd 退化成 .bin"
        assert result["summary"].get("done") == 1


def pump_until(app, predicate, timeout=3.0, interval=0.02):
    """处理事件直到 predicate() 为真或超时。

    不能「提交任务后立刻断言」：跨线程信号要排队到主线程，
    CI 机器上这一步可能比本地慢几十毫秒，立刻断言会偶发失败
    （实测 GitHub Actions 上就挂过一次）。
    """
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(interval)
    app.processEvents()
    return predicate()


class TestHintTracksRunnerState:
    """界面提示必须跟着真实任务状态走，不能残留。"""

    @pytest.fixture(scope="module")
    def app(self):
        pytest.importorskip("PySide6")
        from PySide6.QtWidgets import QApplication

        return QApplication.instance() or QApplication([])

    def test_hint_clears_after_task_finishes(self, app):
        from dlhelper.main_window import MainWindow
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner
        win = MainWindow(tray)
        tray.window = win

        # 同 test_hint_keeps_state_after_set_status：用事件控制运行时长，
        # 不靠 time.sleep 抢时间窗（那条在忙的机器上会偶发失败）。
        release = threading.Event()
        runner.submit("下载 1 个文件", lambda: release.wait(5.0))
        assert pump_until(app, lambda: "后台有任务在执行" in win.hint.text()), (
            "任务在跑时必须显示，实际：" + repr(win.hint.text())
        )

        # 任务结束：不需要任何人调 set_status，提示应自行消失
        release.set()
        assert pump_until(app, lambda: not runner.busy, timeout=5.0)
        assert pump_until(app, lambda: "后台有任务在执行" not in win.hint.text()), (
            "任务结束后提示仍在，界面在撒谎：" + win.hint.text()
        )
        runner.shutdown()

    def test_hint_keeps_state_after_set_status(self, app):
        from dlhelper.main_window import MainWindow
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner
        win = MainWindow(tray)
        tray.window = win

        # 用事件让任务**可控地**保持运行，而不是靠 time.sleep(0.6) 抢时间窗。
        # 原来那条在机器忙时任务会先结束，于是「后台有任务在执行」根本来不及出现——
        # 实测偶发失败过一次（2026-12-14 全量跑）。测的是「提示跟随状态」，
        # 不是「0.6 秒够不够用」。
        release = threading.Event()
        runner.submit("x", lambda: release.wait(5.0))
        assert pump_until(app, lambda: runner.busy), "任务应已进入运行态"

        tray.set_status("正在下载 1 个文件")
        assert pump_until(app, lambda: "后台有任务在执行" in win.hint.text()), (
            "set_status 之后仍应带上后台状态，实际：" + repr(win.hint.text())
        )

        release.set()
        assert pump_until(app, lambda: not runner.busy, timeout=5.0)
        assert pump_until(app, lambda: "后台有任务在执行" not in win.hint.text())
        runner.shutdown()

    def test_hint_refresh_works_without_show(self, app):
        """窗口未显示（未走 showEvent）时，_refresh_hint 也必须能刷新提示。

        托盘常驻场景窗口是隐藏的，提示仍要正确；只是定时器被刻意停掉。
        """
        from dlhelper.main_window import MainWindow
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner
        win = MainWindow(tray)
        tray.window = win

        runner.submit("x", lambda: time.sleep(0.6))
        assert pump_until(app, lambda: (win._refresh_hint() or True)
                      and "后台有任务在执行" in win.hint.text()), (
            "窗口未显示时 _refresh_hint 也要能反映状态，实际：" + repr(win.hint.text())
        )

        assert pump_until(app, lambda: not runner.busy, timeout=5.0)
        win._refresh_hint()
        assert "后台有任务在执行" not in win.hint.text()
        runner.shutdown()


class TestLedgerPathIsStable:
    """账本默认位置必须与工作目录无关，否则去重记录会分散到各处。"""

    def test_default_ledger_path_is_absolute(self):
        from pathlib import Path

        from dlhelper.downloader import default_ledger_path

        path = default_ledger_path()
        assert path.is_absolute(), "相对路径会跟着工作目录漂移"
        assert path.name == "ledger.json"
        assert Path(os.environ["DLHELPER_HOME"]) in path.parents, (
            "测试环境下必须落在 DLHELPER_HOME，不能污染真实目录"
        )

    def test_tray_args_uses_stable_ledger(self):
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path.cwd()))
        import tray_main

        args = tray_main._TrayArgs(folder="")
        assert Path(args.ledger).is_absolute()

class TestSessionTokenIsCarriedAcrossStages:
    """回归：解析与下载分属两个 QuarkClient 时，必须沿用同一个 stoken。

    实测（2026-11-23，夸克分享 https://pan.quark.cn/s/55c3ef544560）：
      - 同一个 client 内 list_files 后立刻 get_direct_link：preview 成功
      - 解析用 client A、下载用 client B：download 回 41020
        「转存文件token校验异常」
    原因是 fid_token 与 stoken 属同一次会话。托盘正是分两阶段开 client 的，
    所以 stoken 必须显式传递。
    """

    def test_parse_share_only_can_return_session(self, monkeypatch):
        from dlhelper import cli

        class FakeClient:
            stoken = "STOKEN-123"

            def __init__(self, *a, **kw) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def list_files(self):
                return "TREE"

        # 重构后 parse_share_only 走 Provider 端口
        import dlhelper.app.parse as app_parse

        class FakeProvider:
            name = "fake"
            share_key = "x"
            session_token = "STOKEN-123"

            def open(self) -> None:
                pass

            def close(self) -> None:
                pass

            def list_files(self):
                return "TREE"

            def get_direct_link(self, item):
                return None

            def download_headers(self, link):
                return {}

            def adopt_session(self, token):
                pass

        monkeypatch.setattr(app_parse, "make_provider", lambda url, pwd="": FakeProvider())

        assert cli.parse_share_only("x") == "TREE"
        assert cli.parse_share_only("x", return_session=True) == ("TREE", "STOKEN-123")

    def test_download_tree_adopts_given_stoken(self, tmp_path, monkeypatch):
        """download_tree 收到 stoken 时必须交给 client，不能自己另起会话。"""
        from dlhelper import cli
        from dlhelper.models import FileTree, RemoteFile, ShareInfo

        adopted = {}

        class FakeClient:
            share_key = "sk"

            def __init__(self, *a, **kw) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def adopt_session(self, stoken):
                adopted["stoken"] = stoken

            def get_direct_link(self, item):
                class Link:
                    url = "https://example.invalid/f.bin"
                    expires_in = 3600
                    via = "test"

                return Link()

            def download_headers(self, link):
                return {}

        class FakeGhd:
            def add(self, url, **kw):
                class Task:
                    task_id = "T1"
                    name = kw.get("name") or ""

                return Task()

            def task(self, task_id):
                class T:
                    status = "completed"
                    name = "a.bin"
                    error = None

                return T()

            def remove(self, *a):
                return None

        import dlhelper.app.download as app_dl

        monkeypatch.setattr(
            app_dl, "make_provider", lambda url, pwd="": _fake_provider_class(FakeClient)()
        )

        import dlhelper.downloader as dl

        monkeypatch.setattr(dl, "GhostDownloader", FakeGhd)

        tree = FileTree(info=ShareInfo(share_key="sk"), files=[])

        class Args:
            ledger = str(tmp_path / "l.json")
            retries = 0
            interval = 0.01
            no_wait = True

        cli.download_tree(
            tree, "share", "", [RemoteFile(fid="f", name="a.bin", size=1)],
            str(tmp_path), Args, stoken="STOKEN-123",
        )

        assert adopted.get("stoken") == "STOKEN-123", (
            "下载阶段必须沿用解析阶段的 stoken，否则 41020"
        )

    def test_adopt_session_sets_token(self):
        from dlhelper.quark import QuarkClient

        client = QuarkClient("https://pan.quark.cn/s/abc123")
        try:
            assert client.stoken == ""
            client.adopt_session("TOKEN-XYZ")
            assert client.stoken == "TOKEN-XYZ"
            # 空值不应把已有会话清掉
            client.adopt_session("")
            assert client.stoken == "TOKEN-XYZ"
        finally:
            client.close()

    def test_tray_main_passes_stoken_between_stages(self):
        import inspect
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path.cwd()))
        import tray_main

        src = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert "return_session=True" in src, "解析阶段必须带回 stoken"
        assert "stoken=stoken" in src, "下载阶段必须把 stoken 传下去"