"""托盘版入口：双击即启动。

界面说明：
- 首次启动会显示一个主窗口（任务说明 + 操作按钮），双击额外启动的实例
  或双击托盘图标都会把窗口唤到前台。关闭窗口只是收进托盘，不退出程序。
- 处理分享时：解析在后台线程，勾选窗口回主线程弹出，下载再回后台。
  这样既不会卡死界面，也不会因为跨线程操作 Qt 而崩溃。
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


def _run_doctor() -> int:
    """--doctor：自检并把结果同时写日志 + 弹消息框。

    托盘是 windowed exe，没有控制台，出问题时用户只能看到一句
    「未安装 OCR 依赖」，看不出到底缺什么（实测：模块在包里，
    缺的是 onnxruntime 的 DLL）。这个入口让排障有据可查。
    """
    import io
    from contextlib import redirect_stdout

    from dlhelper.cli import cmd_doctor

    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cmd_doctor(None)
    report = buf.getvalue()
    _log("=== doctor ===\n" + report)

    # 有控制台（比如从 cmd 里跑 dl-helper 版）就直接打印；
    # 托盘双击启动时 stdout 是 None，只写日志 + 弹窗。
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
    """--login：配置百度登录态。

    托盘/打包版是无控制台程序，不能靠 input() 读输入，所以要出界面。
    界面放在 dlhelper.login_panel，与托盘菜单的「配置百度登录态…」
    共用同一个非模态面板——两处各写一份必然漂移。

    这里只多做一件事：exe 没有常驻托盘兜底，所以面板一关就结束事件循环，
    保持「配完就返回」的命令行语义。面板内部不弹模态子对话框，
    联网验证在后台线程跑，界面不会僵住（原先 QDialog.exec() 会）。
    """
    try:
        from PySide6.QtWidgets import QApplication

        from dlhelper.login_panel import open_login_panel
        from dlhelper.task_runner import TaskRunner

        app = QApplication.instance() or QApplication(sys.argv)

        class _Host:
            """最小托盘替身：面板只用到 runner / set_status / after。"""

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
    """--cli：把参数交给命令行入口。

    为什么合并成一个 exe（实测 2026-12-11，见 docs/decisions-packaging-refactor.md）：
    托盘版和命令行版共用同一份源码，只是入口不同，分开打包等于把
    Python 运行时 + Qt 重复带两份（269.6MB + 116.3MB）。

    这个 exe 是 **console 子系统**（PE Subsystem=3），所以命令行输出
    开箱即用：父进程（cmd/PowerShell）在启动时就把 stdout 接好了，
    也会正常等待进程结束。不需要 AttachConsole，也不需要重定向检测
    ——那条路实测走不通，详见 console_bridge 的模块说明。
    """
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
    # --cli 必须最先判断：它后面跟的是命令行子命令（ls / get / pick / doctor…），
    # 不能被下面的 --doctor / --login 抢走。
    # 组装根：注册内置网盘（见 dlhelper.cli._bootstrap 的说明）
    from dlhelper.adapters.netdisk import register_builtin_providers
    from dlhelper.ports.provider import set_bootstrap

    set_bootstrap(register_builtin_providers)
    register_builtin_providers()

    argv = sys.argv[1:]
    if argv and argv[0] == "--cli":
        return _run_cli(argv[1:])

    # 以下都是 GUI 路径：先把控制台藏掉再碰 Qt。
    # 顺序不能反——实测反了会留下一个孤儿控制台窗口。
    if argv:
        # 带其它参数（--doctor / --login）也算命令行用法，保留控制台
        pass
    else:
        from dlhelper.console_bridge import detach_console_for_gui

        detach_console_for_gui()

    if "--doctor" in sys.argv:
        return _run_doctor()
    if "--login" in sys.argv:
        return _run_login()

    try:
        from dlhelper.single_instance import InstanceLock, activate_existing
    except Exception as exc:  # noqa: BLE001
        _log(f"导入失败: {exc}")
        return 1

    lock = InstanceLock()
    if not lock.__enter__().acquired:
        # 已有实例在跑：唤起它的窗口，然后自己退出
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

        # 勾选窗口是 exec() 出来的嵌套事件循环：用户连点两次「解析」会叠出
        # 两个窗口。以前靠 30 秒去重顺手挡住了，现在手动入口不再被去重拦，
        # 就得自己守这道门。
        picking = {"active": False}

        def _release() -> None:
            """放行下一次解析。任何出口都要调，否则界面永远说「已经有窗口开着」。"""
            picking["active"] = False

        def on_share(ref: object) -> None:
            """主线程回调：先解析（后台），再勾选（主线程），最后下载（后台）。"""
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

                # 解析完成，回主线程弹勾选窗口
                app.after(lambda: pick_and_download(ref, tree, share, password, stoken))

            runner.submit(f"解析 {ref}", parse_work)

        def pick_and_download(ref, tree, share: str, password: str, stoken: str) -> None:
            """主线程：弹勾选窗口（Qt 控件必须在这里创建）。

            取消时必须 forget(ref)：去重记录留着的话，紧接着再解析同一条
            链接会被闸门挡住，界面就停在「已取消」不动（真实反馈 2026-12-11）。
            """
            try:
                if not tree or not tree.files:
                    app.notify("没有文件", "这个分享里没有可下载的文件")
                    app.set_status("就绪")
                    return

                # 显式注入选文件实现，不再让 flow 反向 import cli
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
                    # 必须带上解析阶段的 stoken：fid_token 与它绑定了同一次会话，
                    # 否则取直链会得到 41020「转存文件token校验异常」。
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
                    # 失败原因必须落到日志里（托盘窗口程序看不到 print）。
                    _log(f"下载失败原因: {message}")
                app.after(lambda title=title, message=message: app.notify(title, message[:200]))
                if title == "下载完成":
                    app.after(lambda: app.set_status("就绪"))
                else:
                    # 失败时不能立刻回到「就绪」把原因盖掉。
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
    """托盘模式下传给下载函数的参数。"""

    def __init__(self, *, folder: str = "") -> None:
        self.folder = folder
        # 用固定路径而不是相对路径：打包后从任意目录双击启动时，
        # 相对路径会让账本跟着工作目录漂移，去重记录形同不存在。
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
    """把 download_tree 的结果变成给用户看的 (标题, 文案)。

    失败时必须带上真实原因（result['events'] 里形如「✗ 文件名：原因」），
    否则界面只剩「成功 0 个，失败 5 个」，用户和日志都查不到为什么失败。
    """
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