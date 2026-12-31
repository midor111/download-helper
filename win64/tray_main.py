from __future__ import annotations
import sys
from pathlib import Path
def _log(message: str) -> None:
    try:
        base = Path.home() / ".dlhelper"
        base.mkdir(parents=True, exist_ok=True)
        with (base / "tray.log").open("a", encoding="utf-8") as handle:
            import datetime
            handle.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {message}\n")
    except OSError:
        pass
def _run_doctor() -> int:
    import io
    from contextlib import redirect_stdout
    from dlhelper.cli import cmd_doctor
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cmd_doctor(None)
    report = buf.getvalue()
    _log("=== doctor ===\n" + report)
    if sys.stdout is not None:
        try:
            print(report)
        except Exception:
            pass
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(sys.argv)
        box = QMessageBox()
        box.setWindowTitle("Download Helper 自检")
        box.setText("全部可用" if code == 0 else "有组件不可用")
        box.setDetailedText(report)
        box.setIcon(QMessageBox.Icon.Information if code == 0 else QMessageBox.Icon.Warning)
        box.exec()
    except Exception as exc:  # noqa: BLE001
        _log(f"自检弹窗失败: {exc}")
    return code
def _run_login() -> int:
    try:
        from PySide6.QtWidgets import QApplication
        from dlhelper.login_panel import open_login_panel
        from dlhelper.task_runner import TaskRunner
        app = QApplication.instance() or QApplication(sys.argv)
        class _Host:
            def __init__(self) -> None:
                self.runner = TaskRunner(max_workers=1)
                self._login_panel = None
                self.status = ""
            def set_status(self, text: str) -> None:
                self.status = text
                _log(f"状态: {text}")
            @staticmethod
            def after(func) -> None:
                func()
        host = _Host()
        panel = open_login_panel(host, runner=host.runner)
        panel.closed.connect(app.quit)
        _log("百度登录态面板已打开")
        app.exec()
        host.runner.shutdown(wait=False)
        _log("百度登录态面板已关闭")
        return 0
    except Exception as exc:  # noqa: BLE001
        _log(f"login 失败: {exc}")
        return 1
def _run_cli(argv: list[str]) -> int:
    from dlhelper.console_bridge import cli_log_path, cli_ready
    cli_ready()
    from dlhelper.cli import main as cli_main
    try:
        code = cli_main(argv)
    finally:
        log = cli_log_path()
        if log:
            print(f"\n[输出已保存到 {log}]")
    return code
def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] == "--cli":
        from dlhelper.adapters.netdisk import register_builtin_providers
        from dlhelper.ports.provider import set_bootstrap
        set_bootstrap(register_builtin_providers)
        register_builtin_providers()
        return _run_cli(argv[1:])
    if not argv:
        from dlhelper.console_bridge import detach_console_for_gui
        detach_console_for_gui()
    if "--doctor" in sys.argv:
        return _run_doctor()
    if "--login" in sys.argv:
        return _run_login()
    from dlhelper.adapters.netdisk import register_builtin_providers
    from dlhelper.ports.provider import set_bootstrap
    set_bootstrap(register_builtin_providers)
    register_builtin_providers()
    try:
        from dlhelper.single_instance import InstanceLock, activate_existing
    except Exception as exc:  # noqa: BLE001
        _log(f"导入失败: {exc}")
        return 1
    lock = InstanceLock()
    if not lock.__enter__().acquired:
        activate_existing()
        _log("已有实例在运行，已请求唤起窗口")
        return 0
    try:
        from dlhelper.ghd import download_folder
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp
    except Exception as exc:  # noqa: BLE001
        _log(f"导入失败: {exc}")
        lock.release()
        return 1
    try:
        output_folder = download_folder("")
        app = TrayApp(auto_clipboard=True, folder=output_folder)
        runner = TaskRunner(max_workers=2, parent=app)
        app.runner = runner
        runner.started.connect(lambda name: _log(f"任务开始: {name}"))
        runner.finished.connect(lambda name: _log(f"任务完成: {name}"))
        runner.failed.connect(lambda name, err: _log(f"任务失败 {name}: {err}"))
        picking = {"active": False}
        def _release() -> None:
            picking["active"] = False
        def on_share(ref: object) -> None:
            _log(f"检测到分享: {ref}")
            if picking["active"]:
                _log(f"已有勾选窗口，忽略重复请求: {ref}")
                app.set_status("已有一个选择文件的窗口开着，请先处理它")
                return
            picking["active"] = True
            app.set_status(f"正在解析 {ref}")
            def parse_work() -> None:
                from dlhelper.cli import parse_share_only
                share = getattr(ref, "url", str(ref))
                password = getattr(ref, "password", "")
                try:
                    tree, stoken = parse_share_only(share, password, return_session=True)
                except Exception as exc:  # noqa: BLE001
                    _log(f"解析失败: {exc}")
                    _release()
                    app.after(lambda: app.notify("解析失败", str(exc)[:120]))
                    app.after(lambda: app.set_status("就绪"))
                    return
                app.after(lambda: pick_and_download(ref, tree, share, password, stoken))
            runner.submit(f"解析 {ref}", parse_work)
        def pick_and_download(ref, tree, share: str, password: str, stoken: str) -> None:
            try:
                if not tree or not tree.files:
                    app.notify("没有文件", "这个分享里没有可下载的文件")
                    app.set_status("就绪")
                    return
                from dlhelper.cli import _choose_files
                args = _TrayArgs(folder=app.folder or output_folder)
                files, folder = _choose_files(tree, args.folder, args)
                if files is None:
                    app.forget(ref)
                    app.set_status("已取消　·　可以再解析一次")
                    app.notify("已取消", "没有选择任何文件")
                    return
            finally:
                _release()
            if folder:
                app.sync_folder(folder)
                args.folder = folder
            app.set_status(f"正在下载 {len(files)} 个文件")
            def download_work() -> None:
                from dlhelper.cli import download_tree
                _log(f"开始下载 {len(files)} 个文件 -> {folder}")
                try:
                    result = download_tree(
                        tree, share, password, files, folder, args, stoken=stoken
                    )
                except Exception as exc:  # noqa: BLE001
                    _log(f"下载失败: {exc}")
                    app.after(lambda: app.notify("下载失败", str(exc)[:120]))
                    app.after(lambda: app.set_status("就绪"))
                    return
                summary = result.get("summary", {})
                _log(f"下载结束: {summary}")
                title, message = _download_outcome(result)
                if title != "下载完成":
                    _log(f"下载失败原因: {message}")
                app.after(lambda title=title, message=message: app.notify(title, message[:200]))
                if title == "下载完成":
                    app.after(lambda: app.set_status("就绪"))
                else:
                    app.after(lambda message=message: app.set_status(message))
            runner.submit(f"下载 {len(files)} 个文件", download_work)
        app.share_detected.connect(on_share)
        _log(f"托盘启动，输出目录: {output_folder or '(下载器默认)'}")
        app.show_main_window()
        return app.run()
    except Exception as exc:  # noqa: BLE001
        _log(f"启动失败: {exc}")
        import traceback
        _log(traceback.format_exc())
        return 1
    finally:
        lock.release()
class _TrayArgs:
    def __init__(self, *, folder: str = "") -> None:
        self.folder = folder
        from dlhelper.downloader import default_ledger_path
        self.ledger = str(default_ledger_path())
        self.retries = 2
        self.interval = 3.0
        self.dry_run = False
        self.cli = False
        self.gui = True
        self.no_wait = False
        self.pwd = ""
def _download_outcome(result: dict) -> tuple[str, str]:
    summary = result.get("summary", {}) or {}
    done = int(summary.get("done", 0)) + int(summary.get("skipped", 0))
    failed = int(summary.get("failed", 0))
    if not failed:
        return "下载完成", f"成功 {done} 个，失败 {failed} 个"
    from dlhelper.flow import _failure_hint
    reason = _failure_hint(result)
    title = "下载失败" if not done else "部分失败"
    return title, f"成功 {done} 个，失败 {failed} 个 · {reason}"
if __name__ == "__main__":
    sys.exit(main())
