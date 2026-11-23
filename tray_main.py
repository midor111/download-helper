"""托盘版入口：双击即启动，不显示控制台。

关键点：
- 耗时处理（解析 + 推送下载 + 轮询）必须放后台线程，
  否则 UI 会卡死数小时（详见 dlhelper/task_runner.py 的说明）。
- 无控制台时把日志写到 ~/.dlhelper/tray.log，便于排查。
"""

from __future__ import annotations

import sys
from pathlib import Path


def _log(message: str) -> None:
    """无控制台时把日志写到本地文件。"""
    try:
        base = Path.home() / ".dlhelper"
        base.mkdir(parents=True, exist_ok=True)
        with (base / "tray.log").open("a", encoding="utf-8") as handle:
            import datetime

            handle.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {message}\n")
    except OSError:
        pass


def main() -> int:
    try:
        from dlhelper.ghd import download_folder
        from dlhelper.tray import TrayApp
        from dlhelper.task_runner import TaskRunner
    except Exception as exc:  # noqa: BLE001
        _log(f"导入失败: {exc}")
        return 1

    try:
        output_folder = download_folder("")
        app = TrayApp(auto_clipboard=True, folder=output_folder)

        # 后台执行器：保证 UI 永不因为下载而卡住
        runner = TaskRunner(max_workers=2, parent=app)

        runner.started.connect(lambda name: _log(f"任务开始: {name}"))
        runner.finished.connect(lambda name: _log(f"任务完成: {name}"))
        runner.failed.connect(
            lambda name, err: (_log(f"任务失败 {name}: {err}"), app.notify("处理失败", err[:120]))
        )

        def on_share(ref: object) -> None:
            _log(f"检测到分享: {ref}")
            from dlhelper.cli import _handle_share_interactive

            def work() -> None:
                # 构造与命令行一致的参数对象。folder 用托盘当前的输出目录，
                # 否则用户在界面里改过的目录会被丢掉。
                args = _TrayArgs(folder=app.folder or output_folder)
                _handle_share_interactive(
                    ref, args, on_folder_chosen=lambda f: app.sync_folder(f)
                )

            runner.submit(f"处理 {ref}", work)

        app.share_detected.connect(on_share)
        app.runner = runner  # 持有引用，避免被回收

        _log(f"托盘启动，输出目录: {output_folder or '(下载器默认)'}")
        return app.run()
    except Exception as exc:  # noqa: BLE001
        _log(f"启动失败: {exc}")
        return 1


class _TrayArgs:
    """托盘模式下传给 _handle_share_interactive 的参数。"""

    def __init__(self, *, folder: str = "") -> None:
        self.folder = folder
        self.ledger = ".dlhelper/ledger.json"
        self.retries = 2
        self.interval = 3.0
        self.dry_run = False
        self.cli = False
        self.gui = True
        self.no_wait = False
        self.pwd = ""


if __name__ == "__main__":
    sys.exit(main())