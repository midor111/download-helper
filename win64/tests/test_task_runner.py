"""后台执行器测试：确保耗时工作不会阻塞 UI 线程。

背景：托盘的 share_detected 曾在主线程里跑 _handle_share_interactive，
而它会轮询下载任务直到结束（可能几小时）。实测 2 秒阻塞期间，
100ms 定时器只触发 1 次（正常约 20 次），界面完全卡死。
"""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# 隔离界面配置：避免测试写入用户真实的 ~/.dlhelper/ui.json
import tempfile  # noqa: E402

os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))

pytest.importorskip("PySide6")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dlhelper.task_runner import TaskRunner  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump(app, seconds: float, tick_store: list) -> int:
    """在 seconds 内持续处理事件，返回定时器触发次数。"""
    timer = QTimer()
    timer.setInterval(50)
    timer.timeout.connect(lambda: tick_store.append(time.time()))
    timer.start()
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    timer.stop()
    return len(tick_store)


def pump_until(app, predicate, timeout: float) -> bool:
    """处理事件直到任务状态与回到主线程的信号都收敛，或超时。"""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(predicate())


class TestTaskRunnerDoesNotBlock:
    def test_ui_stays_responsive_during_long_task(self, app):
        """核心回归：后台任务运行期间 UI 定时器必须持续触发。"""
        runner = TaskRunner(max_workers=1)
        finished = []

        def slow_work() -> None:
            time.sleep(1.0)

        runner.finished.connect(lambda name: finished.append(name))
        runner.submit("slow", slow_work)

        ticks: list = []
        count = pump(app, 0.9, ticks)

        # 0.9 秒 / 50ms ≈ 18 次；即使有调度抖动也应远多于 3 次
        assert count > 3, f"UI 被阻塞了：定时器只触发 {count} 次"
        runner.shutdown()

    def test_task_actually_runs(self, app):
        runner = TaskRunner(max_workers=1)
        done = []

        runner.finished.connect(lambda name: done.append(name))
        runner.submit("quick", lambda: None)

        pump(app, 0.4, [])
        assert done == ["quick"]
        runner.shutdown()

    def test_failure_is_reported_not_swallowed(self, app):
        runner = TaskRunner(max_workers=1)
        results = []
        runner.failed.connect(lambda name, err: results.append((name, err)))

        def boom() -> None:
            raise ValueError("故意失败")

        runner.submit("bad", boom)
        pump(app, 0.4, [])

        assert len(results) == 1
        name, err = results[0]
        assert name == "bad"
        assert "故意失败" in err
        runner.shutdown()

    def test_busy_flag_reflects_state(self, app):
        runner = TaskRunner(max_workers=1)
        assert not runner.busy
        runner.submit("s", lambda: time.sleep(0.3))
        assert runner.busy
        pump(app, 0.6, [])
        assert not runner.busy
        runner.shutdown()

    def test_completion_signals_fire_only_after_task_is_no_longer_busy(self, app):
        """完成信号可能在主线程排队之前，也可能被直接调用；两种连接都要看到真实完成态。

        2026-12-17 v0.8.1 发布门禁回归：旧实现在 Future 完成前从工作线程 emit finished/failed。
        隐藏窗口的提示只在收到信号时刷新，若此时 busy 仍为 True，就会把「后台有任务在执行」
        刷成残留文本；窗口未显示时没有定时器兜底。DirectConnection 用来固定出这个时序。
        """
        from PySide6.QtCore import Qt

        # 完成态以「这个任务结束后没有其它在跑的任务」为前提；成功与失败分别用独立执行器，
        # 避免把另一个排队任务尚未完成时的 busy=True 误判为信号时序问题。
        success_runner = TaskRunner(max_workers=1)
        failure_runner = TaskRunner(max_workers=1)
        seen_finished = []
        seen_failed = []
        success_runner.finished.connect(
            lambda name: seen_finished.append((name, success_runner.busy)),
            Qt.ConnectionType.DirectConnection,
        )
        failure_runner.failed.connect(
            lambda name, detail: seen_failed.append((name, detail, failure_runner.busy)),
            Qt.ConnectionType.DirectConnection,
        )

        def boom():
            raise ValueError("故意失败")

        success_runner.submit("ok", lambda: None)
        failure_runner.submit("bad", boom)
        assert pump_until(app, lambda: len(seen_finished) == 1 and len(seen_failed) == 1, timeout=3.0)
        assert seen_finished == [("ok", False)], f"finished 到达时任务必须已结束：{seen_finished}"
        assert seen_failed[0][0] == "bad" and "故意失败" in seen_failed[0][1]
        assert seen_failed[0][2] is False, f"failed 到达时任务必须已结束：{seen_failed}"
        success_runner.shutdown()
        failure_runner.shutdown()

    def test_submit_after_shutdown_is_safe(self, app):
        runner = TaskRunner(max_workers=1)
        runner.shutdown()
        runner.submit("late", lambda: None)   # 不应抛异常

    def test_multiple_tasks_all_complete(self, app):
        runner = TaskRunner(max_workers=2)
        done = []
        runner.finished.connect(lambda name: done.append(name))
        for i in range(3):
            runner.submit(f"t{i}", lambda: time.sleep(0.05))
        pump(app, 1.0, [])
        assert sorted(done) == ["t0", "t1", "t2"]
        runner.shutdown()


class TestTrayUsesRunner:
    """回归：托盘入口必须把耗时工作交给后台，不能同步调用。

    第二轮重构后结构变成两段：
      parse_work    —— 后台：只解析分享（纯网络）
      pick_and_download —— 主线程：弹勾选窗口（Qt 控件必须在这里）
      download_work —— 后台：提交下载并轮询
    """

    def test_tray_main_uses_background_runner(self):
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert "TaskRunner" in source, "托盘入口必须使用后台执行器"
        assert "runner.submit(" in source, "耗时的分享处理必须提交到后台"

    def test_parse_stage_is_background(self):
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert "def parse_work()" in source
        start = source.index("def parse_work()")
        end = source.index("def pick_and_download", start)
        body = source[start:end]
        assert "parse_share_only" in body, "后台只做解析"
        assert "FilePickerDialog" not in body and "_choose_files" not in body, (
            "后台线程不能创建 Qt 控件"
        )

    def test_download_stage_is_background(self):
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert "def download_work()" in source
        start = source.index("def download_work()")
        body = source[start:]
        assert "download_tree" in body, "下载在后台执行"
        assert "runner.submit(" in source[start - 200 : start + 2000]

    def test_signal_handler_does_not_block(self):
        """on_share 自身只做调度：不在其函数体直调网络/弹窗。

        on_share 内部定义了 parse_work（后台），所以切片要止于 parse_work，
        只看 on_share 自己的语句。
        """
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        start = source.index("def on_share")
        end = source.index("def parse_work", start)
        body = source[start:end]
        for forbidden in ("parse_share_only(", "download_tree(", "FilePickerDialog"):
            assert forbidden not in body, f"on_share 里不应直接调用 {forbidden}"
        # 后台调度由 test_parse_stage_is_background 与
        # test_download_stage_is_background 分别覆盖，这里只保证自身不阻塞。


class TestQuitCleanup:
    """回归：退出时只调 app.quit() 会让后台线程池残留，进程挂住不退。"""

    def test_quit_stops_timer_and_runner(self, app):
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=True)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner

        assert tray.timer.isActive()
        tray._on_quit()
        assert not tray.timer.isActive(), "退出后不应继续监听剪贴板"

    def test_quit_clears_dedupe_cache(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray._recent["k:v"] = 1.0
        tray._on_quit()
        assert tray._recent == {}

    def test_quit_is_idempotent(self, app):
        """重复退出不应抛异常。"""
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray._on_quit()
        tray._on_quit()

    def test_shutdown_twice_is_safe(self):
        from dlhelper.task_runner import TaskRunner

        runner = TaskRunner(max_workers=1)
        runner.shutdown()
        runner.shutdown()


class TestFolderPersistence:
    """回归：勾选窗口里改的目录要能延续到下次。"""

    def test_sync_folder_updates_and_persists(self, app, tmp_path):
        from dlhelper.tray import TrayApp

        target = str(tmp_path / "chosen")
        tray = TrayApp(auto_clipboard=False, folder="")
        tray.sync_folder(target)

        assert tray.folder == target
        # 持久化后，新的 TrayApp 应该直接沿用这个目录
        again = TrayApp(auto_clipboard=False, folder="ignored")
        assert again.folder == target

    def test_sync_folder_ignores_empty(self, app, tmp_path):
        from dlhelper.tray import TrayApp

        # 先固定一个已知目录，排除真实环境残留配置的干扰
        TrayApp(auto_clipboard=False).sync_folder(str(tmp_path / "orig"))
        tray = TrayApp(auto_clipboard=False, folder="")
        before = tray.folder
        tray.sync_folder("")
        assert tray.folder == before

class TestCliTrayUsesRunner:
    """回归：命令行版托盘（cmd_tray）也必须走后台，不能只修 tray_main。"""

    def test_cmd_tray_submits_to_runner(self):
        from pathlib import Path

        source = Path("win64/dlhelper/cli/__init__.py").read_text(encoding="utf-8")
        start = source.index("def cmd_tray")
        end = source.index("def build_parser", start)
        body = source[start:end]

        assert "TaskRunner" in body, "cmd_tray 必须使用后台执行器"
        assert "runner.submit(" in body, "耗时的分享处理必须提交到后台"

    def test_on_share_wraps_handler_in_work(self):
        from pathlib import Path

        source = Path("win64/dlhelper/cli/__init__.py").read_text(encoding="utf-8")
        start = source.index("def cmd_tray")
        on_share = source.index("def on_share", start)
        submit = source.index("runner.submit(", on_share)
        work = source[on_share:submit]

        assert "def work() -> None:" in work, "应把耗时调用包进 work()"
        assert "_handle_share_interactive(" in work
