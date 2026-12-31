"""回归：取消勾选后，再解析同一条链接必须重新弹出选择窗口。

真实反馈（2026-12-11，用户实测）：
  第一次解析弹出了「选择要下载的文件」，关掉；
  再解析同一个链接，界面停在「已从图片识别到 1 个链接」，
  选择窗口再也不出现，下载也不开始。

根因：TrayApp._dispatch 里有个 30 秒去重闸门（DEDUPE_SECONDS）。
它本来是给「剪贴板轮询重复触发」兜底的，但把**用户主动发起**的入口
（点解析 / 选图识别 / 拖文件 / 菜单立即解析）也一起拦了——重新解析
就是重新来一次，被静默 return 掉，界面上什么都不发生。

这条测试守的就是：闸门只拦自动轮询，手动入口永远能过。
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_redispatch_"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dlhelper.extract import ShareRef  # noqa: E402

LINK = "https://pan.quark.cn/s/9f27c9ff4a06"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _ref() -> ShareRef:
    return ShareRef(key="9f27c9ff4a06", netdisk="quark")


def _spy(tray) -> list[ShareRef]:
    got: list[ShareRef] = []
    tray.share_detected.connect(lambda r: got.append(r))
    return got


class TestManualDispatchAlwaysPasses:
    """手动入口不能被去重闸门吃掉。"""

    def test_second_manual_dispatch_emits_again(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got = _spy(tray)

        tray._dispatch(_ref(), manual=True)
        tray._dispatch(_ref(), manual=True)

        assert len(got) == 2, "用户主动再解析一次，必须重新触发流程"
        tray._on_quit()

    def test_cancel_then_retry_reexecutes(self, app):
        """取消勾选 → forget → 再解析：这一串之后必须还能弹窗。"""
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got = _spy(tray)

        tray._dispatch(_ref(), manual=True)
        tray.forget(_ref())          # 勾选窗口被关掉时做的清理
        tray._dispatch(_ref(), manual=True)

        assert len(got) == 2
        tray._on_quit()

    def test_forget_clears_record(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        ref = _ref()
        tray._dispatch(ref, manual=True)
        assert tray._recent, "_dispatch 之后应当留下去重记录"

        tray.forget(ref)
        assert not tray._recent, "forget 之后记录必须清空"
        tray._on_quit()

    def test_main_window_parse_button_is_manual(self, app):
        """主窗口的「解析」按钮点两次都要能重新走流程。"""
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray.show_main_window()
        got = _spy(tray)

        tray.window.input.setText(LINK)
        tray.window._on_parse_clicked()
        tray.window._on_parse_clicked()

        assert len(got) == 2, "点两次解析按钮应触发两次（取消后重试靠这个）"
        tray._on_quit()

    def test_main_window_clipboard_button_is_manual(self, app):
        from PySide6.QtGui import QGuiApplication

        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        tray.show_main_window()
        got = _spy(tray)

        QGuiApplication.clipboard().setText(LINK)
        tray.window._on_clipboard()
        tray.window._on_clipboard()

        assert len(got) == 2
        tray._on_quit()


class TestAutoPollingStillDeduped:
    """自动轮询的节流不能被拆掉：复制一次链接只该触发一次。"""

    def test_repeated_auto_dispatch_is_blocked(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got = _spy(tray)

        tray._dispatch(_ref())          # 自动入口
        tray._dispatch(_ref())

        assert len(got) == 1, "自动轮询仍要去重，否则一次复制会触发多次下载"
        tray._on_quit()

    def test_auto_then_manual_still_works(self, app):
        """自动触发过之后，用户再手动点一次，仍然要能重新走。"""
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        got = _spy(tray)

        tray._dispatch(_ref())
        tray._dispatch(_ref(), manual=True)

        assert len(got) == 2
        tray._on_quit()


class TestNoStackedPicker:
    """去重放开后，不能反过来叠出两个勾选窗口。"""

    def test_tray_guards_concurrent_pick(self):
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert 'picking["active"]' in source, "解析阶段必须自己守门，防止叠窗"
        assert "_release()" in source, "每个出口都要能放行下一次解析"

    def test_release_on_parse_failure(self):
        """解析失败也必须放行，否则之后再点就永远说「已经有窗口开着」。"""
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        start = source.index("def parse_work()")
        end = source.index("def pick_and_download", start)
        assert "_release()" in source[start:end], (
            "解析失败分支必须调 _release()，否则闸门永久关闭"
        )

    def test_cancel_calls_forget(self):
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        start = source.index("def pick_and_download")
        end = source.index("app.share_detected.connect", start)
        assert "app.forget(ref)" in source[start:end], (
            "取消勾选后要清掉去重记录，否则再解析会被自动闸门挡住"
        )

    def test_cancel_status_is_not_a_dead_end(self):
        """取消后界面不能只说「已取消」就没了——要表明还能再解析。"""
        from pathlib import Path

        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert "可以再解析一次" in source
