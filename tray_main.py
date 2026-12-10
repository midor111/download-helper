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

    托盘是无控制台程序，不能靠 input() 读输入。
    这里弹一个简单对话框收两个值，验证后写环境变量。
    """
    try:
        from PySide6.QtWidgets import (
            QApplication,
            QDialog,
            QDialogButtonBox,
            QFormLayout,
            QLabel,
            QLineEdit,
            QMessageBox,
            QVBoxLayout,
        )

        from dlhelper.baidu import _normalize_bduss, _normalize_cookie_value
        from dlhelper.credential_store import save_baidu_login, verify_baidu_login

        app = QApplication.instance() or QApplication(sys.argv)
        dialog = QDialog()
        dialog.setWindowTitle("配置百度登录态")
        dialog.resize(560, 260)

        layout = QVBoxLayout(dialog)
        layout.addWidget(
            QLabel(
                "百度大文件（>50MB）需要你的登录态。\n\n"
                "取法：浏览器登录 pan.baidu.com → F12 → Application → "
                "Cookies → https://pan.baidu.com\n"
                "找到 BDUSS 和 STOKEN 两行，复制 Value 列。\n\n"
                "值只存在你的电脑里，本程序不上传、不写日志。"
            )
        )

        form = QFormLayout()
        bduss_edit = QLineEdit()
        bduss_edit.setPlaceholderText("粘贴 BDUSS")
        stoken_edit = QLineEdit()
        stoken_edit.setPlaceholderText("粘贴 STOKEN")
        form.addRow("BDUSS：", bduss_edit)
        form.addRow("STOKEN：", stoken_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return 0

        bduss = _normalize_bduss(bduss_edit.text())
        stoken = _normalize_cookie_value(stoken_edit.text(), "STOKEN")
        if not bduss or not stoken:
            QMessageBox.warning(None, "两个值都要填", "BDUSS 和 STOKEN 都不能空。")
            return 2

        ok, message = verify_baidu_login(bduss, stoken)
        if not ok:
            QMessageBox.warning(
                None,
                "验证没通过",
                f"{message}\n\n可能是 cookie 复制不全或已过期。仍要写入吗？",
            )

        saved, save_message = save_baidu_login(bduss, stoken)
        if not saved:
            QMessageBox.critical(None, "写入失败", save_message)
            return 1

        QMessageBox.information(
            None,
            "完成",
            "已保存。\n\n新开的程序会自动读到；已经开着的需要重启一次。",
        )
        _log("百度登录态已配置")
        return 0
    except Exception as exc:  # noqa: BLE001
        _log(f"login 失败: {exc}")
        return 1


def main() -> int:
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

        def on_share(ref: object) -> None:
            """主线程回调：先解析（后台），再勾选（主线程），最后下载（后台）。"""
            _log(f"检测到分享: {ref}")
            app.set_status(f"正在解析 {ref}")

            def parse_work() -> None:
                from dlhelper.cli import parse_share_only

                share = getattr(ref, "url", str(ref))
                password = getattr(ref, "password", "")
                try:
                    tree, stoken = parse_share_only(share, password, return_session=True)
                except Exception as exc:  # noqa: BLE001
                    _log(f"解析失败: {exc}")
                    app.after(lambda: app.notify("解析失败", str(exc)[:120]))
                    app.after(lambda: app.set_status("就绪"))
                    return

                # 解析完成，回主线程弹勾选窗口
                app.after(lambda: pick_and_download(tree, share, password, stoken))

            runner.submit(f"解析 {ref}", parse_work)

        def pick_and_download(tree, share: str, password: str, stoken: str) -> None:
            """主线程：弹勾选窗口（Qt 控件必须在这里创建）。"""
            if not tree or not tree.files:
                app.notify("没有文件", "这个分享里没有可下载的文件")
                app.set_status("就绪")
                return

            from dlhelper.cli import _choose_files

            args = _TrayArgs(folder=app.folder or output_folder)
            files, folder = _choose_files(tree, args.folder, args)
            if files is None:
                app.set_status("已取消")
                app.notify("已取消", "没有选择任何文件")
                return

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
                done = summary.get("done", 0) + summary.get("skipped", 0)
                failed = summary.get("failed", 0)
                app.after(
                    lambda: app.notify(
                        "下载完成" if not failed else "部分失败",
                        f"成功 {done} 个，失败 {failed} 个",
                    )
                )
                app.after(lambda: app.set_status("就绪"))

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


if __name__ == "__main__":
    sys.exit(main())