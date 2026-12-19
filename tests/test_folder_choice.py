"""输出目录选择回归：非模态选目录、记住选择，并让所选目录真正进入下载任务。"""

from __future__ import annotations

import argparse
import os
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """每个用例用独立的 DLHELPER_HOME，不碰用户真实的 ui.json。"""
    monkeypatch.setenv("DLHELPER_HOME", str(tmp_path / "home"))
    return tmp_path


def _tree():
    from dlhelper.models import FileTree, RemoteFile, ShareInfo

    return FileTree(
        info=ShareInfo(share_key="k", title="测试分享"),
        files=[RemoteFile(fid="f1", name="a.bin", size=10)],
    )


def _window(app, folder: str = ""):
    from dlhelper.main_window import MainWindow
    from dlhelper.tray import TrayApp

    tray = TrayApp(auto_clipboard=False, folder=folder)
    win = MainWindow(tray)
    tray.window = win
    return tray, win


def _pump(app, predicate, timeout: float = 2.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return predicate()


class TestDirectoryPicker:
    def test_shows_non_modal_dialog_and_returns_selected_folder(self, app, tmp_path):
        from dlhelper.picker import DirectoryPicker

        target = tmp_path / "chosen"
        target.mkdir()
        got: list[str] = []
        picker = DirectoryPicker()
        picker.pick(str(tmp_path), got.append)
        app.processEvents()

        dialog = picker._dialog
        assert dialog is not None and dialog.isVisible(), "选目录窗口没有显示"
        assert not dialog.isModal(), "选目录不能用模态窗口阻塞主界面"
        assert dialog.testOption(QFileDialog.Option.DontUseNativeDialog)
        assert dialog.testOption(QFileDialog.Option.ShowDirsOnly)

        dialog.setDirectory(str(target))
        app.processEvents()
        dialog.accept()
        app.processEvents()

        assert len(got) == 1, "选完目录没有回调结果"
        assert Path(got[0]).resolve() == target.resolve()
        assert picker._dialog is None, "选完后没有释放对话框引用"

    @pytest.mark.parametrize("missing", ["missing", "missing/nested"])
    def test_missing_start_falls_back_to_nearest_existing_folder(self, app, tmp_path, missing):
        from dlhelper.picker import DirectoryPicker

        got: list[str] = []
        picker = DirectoryPicker()
        picker.pick(str(tmp_path / missing), got.append)
        app.processEvents()
        dialog = picker._dialog
        assert dialog is not None
        assert Path(dialog.directory().absolutePath()).resolve() == tmp_path.resolve(), (
            "起始目录不存在时不能回落到进程当前目录"
        )
        dialog.reject()
        app.processEvents()

    def test_cancel_does_not_callback(self, app, tmp_path):
        from dlhelper.picker import DirectoryPicker

        got: list[str] = []
        picker = DirectoryPicker()
        picker.pick(str(tmp_path), got.append)
        app.processEvents()
        picker._dialog.reject()
        app.processEvents()
        assert got == []
        assert picker._dialog is None

    def test_picker_source_does_not_use_blocking_static_directory_dialog(self):
        import inspect

        from dlhelper import picker as picker_mod

        source = inspect.getsource(picker_mod)
        assert "getExistingDirectory(" not in source, (
            "还在用模态的静态系统选目录框；主窗口选目录时会卡住整个界面"
        )


class TestMainWindowFolder:
    def test_window_offers_folder_button_and_keeps_default(self, app, tmp_path):
        default = str(tmp_path / "default")
        tray, win = _window(app, default)
        try:
            assert "选择输出目录" in win.choose_folder_button.text()
            assert str(Path(default)) in win.folder_label.text()
        finally:
            tray._on_quit()

    def test_click_choose_folder_shows_non_modal_and_updates_saved_folder(self, app, tmp_path):
        from dlhelper.picker import DirectoryPicker, load_last_folder

        default = tmp_path / "default"
        target = tmp_path / "picked"
        target.mkdir()
        tray, win = _window(app, str(default))
        win.show()
        app.processEvents()
        try:
            win.choose_folder_button.click()
            app.processEvents()
            picker = getattr(win, "_folder_picker", None)
            assert isinstance(picker, DirectoryPicker), "主窗口没有使用非模态目录选择器"
            dialog = picker._dialog
            assert dialog is not None and dialog.isVisible()
            assert not dialog.isModal()

            dialog.setDirectory(str(target))
            app.processEvents()
            dialog.accept()
            app.processEvents()

            assert Path(tray.folder) == target, "选定的目录没有写回托盘"
            assert Path(win.folder_label.text()) == target, "界面还显示旧目录"
            assert target.name in win.status_label.text() or "输出目录" in win.status_label.text()
            assert Path(load_last_folder()) == target, "选择没有持久化"
        finally:
            tray._on_quit()

        again = _window(app, str(tmp_path / "other"))
        tray2, win2 = again
        try:
            assert Path(tray2.folder) == target, "重启后没有沿用上次选的目录"
            assert Path(win2.folder_label.text()) == target
        finally:
            tray2._on_quit()

    def test_cancel_keeps_previous_folder(self, app, tmp_path):
        from dlhelper.picker import load_last_folder

        default = str(tmp_path / "default")
        tray, win = _window(app, default)
        win.show()
        app.processEvents()
        try:
            win.choose_folder_button.click()
            app.processEvents()
            assert win._folder_picker._dialog is not None
            win._folder_picker._dialog.reject()
            app.processEvents()
            assert Path(tray.folder) == Path(default)
            assert Path(win.folder_label.text()) == Path(default)
            assert load_last_folder() == ""
        finally:
            tray._on_quit()

    def test_background_sync_refreshes_label_on_main_thread(self, app, tmp_path):
        target = tmp_path / "worker-picked"
        target.mkdir()
        tray, win = _window(app, str(tmp_path / "default"))
        win.show()
        app.processEvents()
        try:
            worker = threading.Thread(target=lambda: tray.sync_folder(str(target)))
            worker.start()
            worker.join(5)
            assert not worker.is_alive()
            assert _pump(app, lambda: Path(win.folder_label.text()) == target) or Path(
                win.folder_label.text()
            ) == target, f"后台同步目录后界面仍是旧值：{win.folder_label.text()!r}"
        finally:
            tray._on_quit()


class TestPickerFolder:
    def test_picker_changes_folder_via_non_modal_selector(self, app, tmp_path):
        from dlhelper.picker import DirectoryPicker, FilePickerDialog, load_last_folder

        target = tmp_path / "picked"
        target.mkdir()
        dialog = FilePickerDialog(_tree(), default_folder=str(tmp_path / "default"))
        dialog.show()
        app.processEvents()
        try:
            dialog._choose_folder()
            app.processEvents()
            picker = getattr(dialog, "_folder_picker", None)
            assert isinstance(picker, DirectoryPicker)
            sub = picker._dialog
            assert sub is not None and sub.isVisible() and not sub.isModal()
            sub.setDirectory(str(target))
            app.processEvents()
            sub.accept()
            app.processEvents()
            assert Path(dialog.output_folder) == target
            assert Path(dialog.folder_label.text()) == target
            assert Path(load_last_folder()) == target
            dialog._set_all(True)
            dialog._accept()
            assert Path(dialog.output_folder) == target, "开始下载时用的还是旧目录"
        finally:
            dialog.close()


class _Signal:
    def __init__(self) -> None:
        self._slots = []

    def connect(self, slot) -> None:
        self._slots.append(slot)

    def emit(self, *args) -> None:
        for slot in list(self._slots):
            slot(*args)


class _FakeRunner:
    def __init__(self, *args, **kwargs) -> None:
        self.failed = _Signal()

    def submit(self, name, func) -> None:
        func()


class _FakeTrayApp:
    last = None

    def __init__(self, *, auto_clipboard=True, folder="") -> None:
        self.folder = folder
        self.share_detected = _Signal()
        self.runner = None
        type(self).last = self

    def sync_folder(self, folder: str) -> None:
        if folder:
            self.folder = folder

    def run(self) -> int:
        return 0


class TestFolderReachesDownload:
    def test_cmd_tray_uses_folder_picked_after_startup(self, monkeypatch, tmp_path):
        """CLI 版托盘的 args.folder 是启动旧值，界面改目录后不能继续用旧目录。"""
        from dlhelper import cli, ghd, tray as tray_mod
        from dlhelper import task_runner as tr_mod

        seen = {}

        def fake_handle(ref, args, **kwargs):
            seen["folder"] = args.folder
            seen["args"] = args

        monkeypatch.setattr(tray_mod, "TrayApp", _FakeTrayApp)
        monkeypatch.setattr(tr_mod, "TaskRunner", _FakeRunner)
        monkeypatch.setattr(ghd, "download_folder", lambda default="": str(tmp_path / "ghd-default"))
        monkeypatch.setattr(cli, "_handle_share_interactive", fake_handle)

        initial = str(tmp_path / "startup-folder")
        picked = tmp_path / "picked-in-window"
        picked.mkdir()
        args = argparse.Namespace(
            folder=initial, no_clipboard=True, once=False, cli=False, gui=False,
            share="", ledger=str(tmp_path / "ledger.json"), retries=0, interval=0.01,
            no_wait=True,
        )
        assert cli.cmd_tray(args) == 0
        fake_app = _FakeTrayApp.last
        fake_app.folder = str(picked)
        fake_app.share_detected.emit(object())
        assert Path(seen["folder"]) == picked, "解析前没有读取界面刚选的输出目录"
        assert seen["args"].folder == str(picked)
        assert args.folder == initial, "不应原地改写共享的 CLI 参数"

    def test_flow_forwards_chosen_folder_to_download(self, monkeypatch, tmp_path):
        from dlhelper import flow

        tree = _tree()
        file = tree.files[0]
        seen = {}

        def fake_download(tree_, share, password, files, folder, args, **kwargs):
            seen["folder"] = folder
            return {"summary": {"done": 1}, "events": []}

        monkeypatch.setattr(flow, "parse_share_only", lambda *a, **k: tree)
        monkeypatch.setattr(flow, "download_tree", fake_download)
        ref = type("R", (), {"url": "https://pan.quark.cn/s/abc123", "password": "", "key": "abc123"})()
        args = argparse.Namespace(folder="", ledger=str(tmp_path / "l.json"), retries=0, interval=0.01, no_wait=True)
        target = tmp_path / "chosen"
        target.mkdir()
        flow._handle_share_interactive(ref, args, choose=lambda tree_, default: ([file], str(target)))
        assert Path(seen["folder"]) == target

    def test_downloader_passes_chosen_folder_to_ghd(self, tmp_path):
        from dlhelper.downloader import Downloader
        from dlhelper.ghd import ST_COMPLETED, Task
        from dlhelper.models import RemoteFile
        from dlhelper.quark import DirectLink

        class FakeGhd:
            def __init__(self): self.folders = []
            def add(self, url, *, folder=None, **kw):
                self.folders.append(folder)
                return Task(task_id="T1", name=kw.get("name") or "a.bin", status="waiting")
            def task(self, task_id):
                return Task(task_id=task_id, name="a.bin", status=ST_COMPLETED)
            def remove(self, *ids): pass

        class FakeClient:
            share_key = "k"
            def get_direct_link(self, item):
                return DirectLink(url="https://example.invalid/a.bin", file=item, via="test", expires_in=3600)
            def download_headers(self, link): return {}

        target = tmp_path / "chosen"
        target.mkdir()
        ghd = FakeGhd()
        dl = Downloader(FakeClient(), ghd=ghd, folder=target, ledger_path=tmp_path / "l.json", poll_interval=0.01)
        jobs = dl.run([RemoteFile(fid="f1", name="a.bin", size=10)])
        assert jobs[0].status == "done"
        assert ghd.folders == [target.resolve()], "下载器没有把选定目录传给 ghd"