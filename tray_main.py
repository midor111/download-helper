"""托盘版入口：双击即启动，不显示控制台。

与 dl-helper tray 等价，但打包成无控制台的 exe，
避免每次使用都弹一个黑窗口。
"""

from __future__ import annotations

import sys
from pathlib import Path


def _log(message: str) -> None:
    """无控制台时把日志写到本地文件，便于排查。"""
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
    except Exception as exc:  # noqa: BLE001
        _log(f"导入失败: {exc}")
        return 1

    try:
        app = TrayApp(auto_clipboard=True, folder=download_folder())

        def on_share(ref: object) -> None:
            _log(f"检测到分享: {ref}")
            from dlhelper.cli import _handle_share_interactive

            class _Args:
                folder = ""
                ledger = ".dlhelper/ledger.json"
                retries = 2
                interval = 3.0
                dry_run = False
                cli = False
                gui = True
                no_wait = False

            try:
                _handle_share_interactive(ref, _Args())
            except Exception as exc:  # noqa: BLE001
                _log(f"处理失败: {exc}")
                app.notify("处理失败", str(exc)[:120])

        app.share_detected.connect(on_share)
        _log("托盘启动")
        return app.run()
    except Exception as exc:  # noqa: BLE001
        _log(f"启动失败: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
