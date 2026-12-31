"""托盘与输入解析的离线测试：验证用户能感知的行为。"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dlhelper.extract import ShareRef, extract_from_text  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class TestDragDropWiring:
    """回归：DropTrayIcon 曾经定义了却没被使用，拖图功能实际上不生效。"""

    def test_tray_uses_drop_icon(self, app):
        import dlhelper.ui.tray as mod

        source = open(mod.__file__, encoding="utf-8").read()
        assert "self.tray = DropTrayIcon(" in source, "托盘必须实例化可拖放的图标"
        assert "files_dropped.connect(" in source, "拖放信号必须接到处理函数"

    def test_text_file_drop_extracts_links(self, app, tmp_path):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got: list[ShareRef] = []
        tray.share_detected.connect(lambda r: got.append(r))

        f = tmp_path / "links.txt"
        f.write_text("链接：https://pan.quark.cn/s/drag1234 提取码：ab12", encoding="utf-8")
        tray._on_files_dropped([str(f)])

        assert len(got) == 1
        assert got[0].key == "drag1234"
        assert got[0].password == "ab12"

    def test_unsupported_file_is_ignored_safely(self, app, tmp_path):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got: list[ShareRef] = []
        tray.share_detected.connect(lambda r: got.append(r))

        f = tmp_path / "binary.exe"
        f.write_bytes(b"\x00\x01\x02")
        tray._on_files_dropped([str(f)])   # 不应抛异常
        assert got == []

    def test_missing_file_does_not_crash(self, app, tmp_path):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray._on_files_dropped([str(tmp_path / "nope.txt")])


class TestClipboardHandling:
    def test_detects_link_from_text(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got: list[ShareRef] = []
        tray.share_detected.connect(lambda r: got.append(r))
        tray.handle_text("看看这个 https://pan.quark.cn/s/clip9999")
        assert len(got) == 1
        assert got[0].key == "clip9999"

    def test_ignores_unrelated_text(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got: list[ShareRef] = []
        tray.share_detected.connect(lambda r: got.append(r))
        tray.handle_text("今天天气不错")
        assert got == []

    def test_same_link_not_dispatched_twice(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got: list[ShareRef] = []
        tray.share_detected.connect(lambda r: got.append(r))
        tray.handle_text("https://pan.quark.cn/s/dupkey01")
        tray.handle_text("https://pan.quark.cn/s/dupkey01")
        assert len(got) == 1, "同一链接短时间内不应重复触发"

    def test_different_links_both_dispatched(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got: list[ShareRef] = []
        tray.share_detected.connect(lambda r: got.append(r))
        tray.handle_text("https://pan.quark.cn/s/aaa00001")
        tray.handle_text("https://pan.quark.cn/s/bbb00002")
        assert len(got) == 2


class TestTrayMenu:
    def test_menu_has_expected_actions(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        labels = [a.text() for a in tray.menu.actions() if a.text()]
        assert any("剪贴板" in x for x in labels)
        assert any("图片" in x for x in labels)
        assert any("退出" in x for x in labels)

    def test_clipboard_listener_off_when_requested(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        assert not tray.timer.isActive()

    def test_icon_is_not_null(self, app):
        from dlhelper.tray import make_icon

        assert not make_icon().isNull()
        assert not make_icon(size=128).isNull()
