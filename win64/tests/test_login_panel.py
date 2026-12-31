"""回归：托盘菜单要能配百度登录态，而且走的是同一个非模态面板。

背景（2026-12-10）：百度大文件需要 BDUSS / STOKEN，但配置入口只有
命令行 --login，托盘用户（双击 exe 的那批人）根本碰不到。菜单里补了
「配置百度登录态…」，与 --login 共用 dlhelper.login_panel 这一个面板。

这组测试锁四件事，每条都对应一个踩过的坑：
  1. 菜单里真的有这一项，且点了真的打开面板（不是只打开文档/没反应）
  2. 面板是非模态的：不许 exec()、不许 QMessageBox —— 项目铁律，
     而且打包后模态框会把整个托盘进程卡住
  3. 验证在后台跑、结果回主线程：否则点一下界面就僵住（原先就是这样）
  4. 状态提示不能撒谎：验证失败也写入时，必须说「写入成功但验证没通过」
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_login_"))

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def no_env(monkeypatch):
    """不碰真实用户环境变量：凭证模块读写的是 os.environ。

    注意（2026-12-11 修）：光 `delenv` 不够。有的用例（`test_values_reach_environment`）
    在替身函数里**直接** `os.environ[...] = value`，绕过了 monkeypatch 的记账，
    于是测试结束后这两个变量留在 pytest 进程里。单跑这个文件看不出来，
    但全量跑时 `test_baidu.py` 的匿名 Cookie 用例会读到它，报
    `assert 'THE_BDUSS' == ''`——症状出现在另一个文件，排查成本很高。

    这里在 yield 之后无条件清掉，且用 monkeypatch 记录原值以便恢复。
    """
    from dlhelper import credential_store as cs

    # 记下原值（可能是真实登录态），结束后原样放回
    saved = {
        name: os.environ.get(name)
        for name in (cs.BAIDU_BDUSS_ENV, cs.BAIDU_STOKEN_ENV)
    }
    monkeypatch.delenv(cs.BAIDU_BDUSS_ENV, raising=False)
    monkeypatch.delenv(cs.BAIDU_STOKEN_ENV, raising=False)

    yield monkeypatch

    # 用例可能绕过 monkeypatch 直接写 os.environ，这里兜底清掉
    for name in (cs.BAIDU_BDUSS_ENV, cs.BAIDU_STOKEN_ENV):
        os.environ.pop(name, None)
        if saved[name] is not None:
            os.environ[name] = saved[name]


def _panel(app, runner=None, tray=None):
    """建面板。tray 给定时会接上托盘那条「转主线程 + 状态提示」通道。"""
    from dlhelper.login_panel import BaiduLoginPanel

    panel = BaiduLoginPanel(runner=runner)
    if tray is not None:
        panel.tray = tray
        panel.status_changed.connect(tray.set_status)
    return panel


class TestMenuEntry:
    def test_menu_has_login_action(self, app):
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        labels = [a.text() for a in tray.menu.actions() if a.text()]
        assert any("百度登录态" in x for x in labels), (
            f"托盘菜单里没有配置百度登录态的入口，现有项：{labels}"
        )
        tray._on_quit()

    def _login_action(self, tray):
        """按用户看到的那一项找菜单项，再从它本身上触发。

        不能直接调 tray.configure_baidu_login()：那样「菜单项存在但没接行为」
        这个 bug 是测不出来的（真实事故：图片识别按钮点了没反应，就是这种）。
        """
        for action in tray.menu.actions():
            if "百度登录态" in action.text():
                return action
        raise AssertionError("托盘菜单里没有配置百度登录态的入口")

    def test_menu_click_opens_panel(self, app):
        """文案就是契约：点菜单必须打开面板，而不是没反应。"""
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        self._login_action(tray).trigger()
        app.processEvents()

        panel = getattr(tray, "_login_panel", None)
        assert panel is not None, "点了菜单却没有创建面板"
        assert panel.isVisible(), "面板创建了但没显示出来（用户看到的还是「没反应」）"
        panel.hide()
        tray._on_quit()

    def test_reopen_keeps_single_panel(self, app):
        """重复点菜单只是唤到前台，不能每次堆一个新窗口。"""
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        action = self._login_action(tray)
        action.trigger()
        first = tray._login_panel
        action.trigger()
        app.processEvents()
        assert tray._login_panel is first, "重复点菜单开了第二个面板"
        first.hide()
        tray._on_quit()


class TestPanelLayoutIsUsable:
    """截图核对时发现：面板高度写死 300 会把输入框压扁，中文只剩上半截。"""

    def test_inputs_are_not_squashed(self, app):
        """输入框不能被布局压缩到装不下字——用户看到的就是半截中文。"""
        panel = _panel(app)
        panel.show()
        app.processEvents()
        for edit, label in ((panel.bduss_edit, "BDUSS"), (panel.stoken_edit, "STOKEN")):
            need = edit.sizeHint().height()
            assert edit.height() >= need, (
                f"{label} 输入框被压扁了：实际高 {edit.height()}px，需要 {need}px，"
                "中文会被裁掉下半截"
            )
        panel.close()

    def test_message_owns_its_own_row(self, app):
        """提示必须独占一行，不能和按钮同排。

        实测事故：提示挨着按钮放在 QHBoxLayout 里，布局按「单行」算这块的高度，
        提示换行后的第二行被裁掉——成功态那句「新开的程序会自动读到…」
        在截图里整段消失。用户看到的是话没说完。

        为什么不比对像素高度：offscreen 平台没有真实字体，sizeHint 的换行
        结果不可信（实测同一句话给到 90px）。这里守结构约束，像素由截图核对。
        """
        from PySide6.QtWidgets import QHBoxLayout

        panel = _panel(app)
        parent_layout = panel.message.parentWidget().layout()
        # 找到 message 所在的直接布局：它必须是纵向容器，不能是按钮那一行
        holders = []
        for i in range(parent_layout.count()):
            item = parent_layout.itemAt(i)
            lay = item.layout()
            if lay is None:
                continue
            for j in range(lay.count()):
                if lay.itemAt(j).widget() is panel.message:
                    holders.append(lay)
        assert not any(isinstance(h, QHBoxLayout) for h in holders), (
            "提示被放进了横向按钮行：换行后第二行会被裁掉"
        )
        panel.close()

    def test_window_is_tall_enough_for_content(self, app):
        """窗口高度必须装得下内容，否则布局只能靠压缩控件来凑。"""
        panel = _panel(app)
        panel.show()
        app.processEvents()
        assert panel.height() >= panel.sizeHint().height(), (
            f"窗口高 {panel.height()}px 装不下内容 {panel.sizeHint().height()}px"
        )
        panel.close()


class TestMainWindowEntry:
    """真实反馈：「我这个界面没有找到 login」。

    只做在托盘右键菜单里等于藏起来——用户双击 exe 看到的是主窗口。
    """

    def _window(self, app):
        from dlhelper.main_window import MainWindow
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        win = MainWindow(tray)
        tray.window = win
        return tray, win

    def test_window_has_login_button(self, app, no_env):
        from PySide6.QtWidgets import QPushButton

        tray, win = self._window(app)
        labels = [b.text() for b in win.findChildren(QPushButton)]
        assert any("百度登录态" in x for x in labels), (
            f"主窗口上没有配置登录态的按钮，现有按钮：{labels}"
        )
        tray._on_quit()

    def test_button_opens_panel(self, app, no_env):
        from PySide6.QtWidgets import QPushButton

        tray, win = self._window(app)
        button = next(b for b in win.findChildren(QPushButton) if "百度登录态" in b.text())
        button.click()
        app.processEvents()

        panel = getattr(tray, "_login_panel", None)
        assert panel is not None, "点了主窗口按钮却没创建面板"
        assert panel.isVisible(), "面板创建了但没显示"
        panel.hide()
        tray._on_quit()

    def test_state_label_follows_real_login(self, app, no_env, monkeypatch):
        """状态行读真实环境变量：配了就显示已配置，不能一直是「未配置」。"""
        import dlhelper.credential_store as cs

        tray, win = self._window(app)
        assert "未配置" in win.baidu_state.text()

        monkeypatch.setenv(cs.BAIDU_BDUSS_ENV, "x")
        monkeypatch.setenv(cs.BAIDU_STOKEN_ENV, "y")
        win._refresh_baidu_state()
        assert "已配置" in win.baidu_state.text(), (
            f"配了登录态，窗口还显示：{win.baidu_state.text()!r}"
        )
        tray._on_quit()


class TestPanelIsNonModal:
    def test_no_exec_or_messagebox(self, app):
        """项目铁律：模态会卡死进程（打包后表现为点了就卡住）。

        用 AST 看真实调用，不看字面量：注释和文档里提到 QDialog.exec()
        是解释「为什么不用它」，不该被判成违规。
        """
        import ast

        import dlhelper.login_panel as mod

        tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "exec":
                raise AssertionError("登录面板里出现了 exec()：模态会卡死进程")
            if isinstance(node, ast.Call):
                func = node.func
                name = getattr(func, "attr", None) or getattr(func, "id", None)
                if name in {"QMessageBox", "QDialog", "QFileDialog"}:
                    raise AssertionError(f"登录面板里出现了模态控件：{name}")
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [getattr(n, "name", "") for n in node.names]
                module = getattr(node, "module", "") or ""
                assert "QMessageBox" not in names, "登录面板不应导入 QMessageBox"
                assert "QDialog" not in names, "登录面板不应导入 QDialog"

    def test_login_entry_reuses_panel(self):
        """--login 必须复用同一个面板，不能各写一份表单。"""
        source = Path("win64/tray_main.py").read_text(encoding="utf-8")
        assert "open_login_panel" in source, "--login 没有复用 login_panel"
        assert "QMessageBox" not in source.split("def _run_login")[1].split("def main")[0], (
            "--login 还在弹模态框"
        )

    def test_click_has_immediate_feedback(self, app, no_env, monkeypatch):
        """点保存后立刻要有「正在验证」的提示，不能等联网跑完才有反应。"""
        import dlhelper.login_panel as lp

        started = {"called": False}

        def fake_verify(bduss, stoken):
            started["called"] = True
            return True, "登录态完整（bduss 12345678…）"

        monkeypatch.setattr("dlhelper.credential_store.verify_baidu_login", fake_verify)
        monkeypatch.setattr(
            "dlhelper.credential_store.save_baidu_login", lambda b, s: (True, "ok")
        )
        # 没有执行器时同步执行，验证完的状态必须已经落到界面
        panel = _panel(app)
        panel.bduss_edit.setText("BDUSS=abc; foo=1")
        panel.stoken_edit.setText("STOKEN=def; foo=1")
        panel._on_save()
        assert started["called"], "根本没去验证"
        assert "已保存" in panel.status_text(), f"验证成功后提示是：{panel.status_text()!r}"
        panel.close()


class TestSavesThroughCredentialStore:
    def test_values_reach_environment(self, app, no_env):
        """真的写入（在测试里替掉 setx），并且立刻在当前进程生效。"""
        import dlhelper.credential_store as cs

        saved: dict[str, str] = {}

        def fake_save(bduss, stoken):
            saved["bduss"] = bduss
            saved["stoken"] = stoken
            os.environ[cs.BAIDU_BDUSS_ENV] = bduss
            os.environ[cs.BAIDU_STOKEN_ENV] = stoken
            return True, "已写入用户环境变量"

        no_env.setattr("dlhelper.credential_store.verify_baidu_login", lambda b, s: (True, "ok"))
        no_env.setattr("dlhelper.credential_store.save_baidu_login", fake_save)

        panel = _panel(app)
        # 用户直接粘整段 Cookie 也要能用（与 login 命令同一套归一化）
        panel.bduss_edit.setText("BAIDUID=x; BDUSS=THE_BDUSS; other=1")
        panel.stoken_edit.setText("STOKEN=THE_STOKEN; other=2")
        panel._on_save()

        assert saved["bduss"] == "THE_BDUSS"
        assert saved["stoken"] == "THE_STOKEN"
        assert cs.has_baidu_login(), "写入后当前进程应当立刻读得到"
        assert "已配置" in panel.state_label.text()
        panel.close()

    def test_empty_value_is_rejected_before_network(self, app, no_env, monkeypatch):
        """两个值缺一个就不该发请求，直接说清楚缺什么。"""
        calls = {"n": 0}

        def spy(b, s):
            calls["n"] += 1
            return True, "ok"

        monkeypatch.setattr("dlhelper.credential_store.verify_baidu_login", spy)
        panel = _panel(app)
        panel.bduss_edit.setText("BDUSS=onlybduss")
        panel._on_save()
        assert calls["n"] == 0, "缺 STOKEN 却仍然去验证了"
        assert "都要填" in panel.status_text()
        panel.close()

    def test_clear_forgets_login(self, app, no_env, monkeypatch):
        import dlhelper.credential_store as cs

        monkeypatch.setenv(cs.BAIDU_BDUSS_ENV, "x")
        monkeypatch.setenv(cs.BAIDU_STOKEN_ENV, "y")
        def fake_clear():
            os.environ.pop(cs.BAIDU_BDUSS_ENV, None)
            os.environ.pop(cs.BAIDU_STOKEN_ENV, None)
            return True, "已清除"

        monkeypatch.setattr("dlhelper.credential_store.clear_baidu_login", fake_clear)
        panel = _panel(app)
        panel._on_clear()
        assert not cs.has_baidu_login(), "清除后环境变量还在"
        assert "未配置" in panel.state_label.text(), f"状态没跟着变：{panel.state_label.text()!r}"
        panel.close()


class TestHonestStatus:
    def test_verify_failure_is_not_reported_as_success(self, app, no_env, monkeypatch):
        """验证没通过时仍可写入，但不能把结果说成成功。"""
        monkeypatch.setattr(
            "dlhelper.credential_store.verify_baidu_login",
            lambda b, s: (False, "取不到 bdstoken，登录态不完整"),
        )
        monkeypatch.setattr(
            "dlhelper.credential_store.save_baidu_login", lambda b, s: (True, "ok")
        )
        panel = _panel(app)
        seen: list[str] = []
        panel.status_changed.connect(seen.append)

        panel.bduss_edit.setText("BDUSS=abc")
        panel.stoken_edit.setText("STOKEN=def")
        panel._on_save()

        text = panel.status_text()
        assert "没通过" in text, f"验证失败却报成：{text!r}"
        assert seen and "未通过" in seen[-1], f"托盘状态提示撒谎了：{seen}"
        panel.close()

    def test_verify_failure_still_writes(self, app, no_env, monkeypatch):
        """验证没通过也要真的写进去（用户可能只是想先存着），不能只提示不落盘。"""
        import dlhelper.credential_store as cs

        written: dict[str, str] = {}

        def fake_save(bduss, stoken):
            written["bduss"] = bduss
            written["stoken"] = stoken
            return True, "已写入用户环境变量"

        monkeypatch.setattr(
            "dlhelper.credential_store.verify_baidu_login",
            lambda b, s: (False, "取不到 bdstoken"),
        )
        monkeypatch.setattr("dlhelper.credential_store.save_baidu_login", fake_save)

        panel = _panel(app)
        panel.bduss_edit.setText("BDUSS=abc")
        panel.stoken_edit.setText("STOKEN=def")
        panel._on_save()

        assert written == {"bduss": "abc", "stoken": "def"}, "验证失败时没有写入"
        panel.close()

    def test_save_failure_is_reported(self, app, no_env, monkeypatch):
        monkeypatch.setattr(
            "dlhelper.credential_store.verify_baidu_login", lambda b, s: (True, "ok")
        )
        monkeypatch.setattr(
            "dlhelper.credential_store.save_baidu_login",
            lambda b, s: (False, "写入失败：setx 不可用"),
        )
        panel = _panel(app)
        seen: list[str] = []
        panel.status_changed.connect(seen.append)
        panel.bduss_edit.setText("BDUSS=abc")
        panel.stoken_edit.setText("STOKEN=def")
        panel._on_save()

        assert "写入失败" in panel.status_text()
        assert seen and "失败" in seen[-1]


class TestVerificationRunsInBackground:
    def test_submits_to_runner(self, app, no_env, monkeypatch):
        """有执行器时验证必须进后台：主线程联网会把界面卡住。"""
        import threading

        from dlhelper.task_runner import TaskRunner

        done = {"ok": threading.Event()}
        monkeypatch.setattr(
            "dlhelper.credential_store.verify_baidu_login",
            lambda b, s: (done["ok"].set(), (True, "ok"))[1],
        )
        monkeypatch.setattr(
            "dlhelper.credential_store.save_baidu_login", lambda b, s: (True, "ok")
        )

        runner = TaskRunner(max_workers=1)
        panel = _panel(app, runner=runner)
        panel.bduss_edit.setText("BDUSS=abc")
        panel.stoken_edit.setText("STOKEN=def")
        panel._on_save()

        assert panel.save_button.isEnabled() is False, "验证中的按钮应当禁用（防重复点）"
        assert done["ok"].wait(5), "验证没有提交到后台执行器"
        runner.shutdown(wait=True)
        panel.close()

    def test_result_returns_to_ui(self, app, no_env, monkeypatch):
        import threading

        from dlhelper.task_runner import TaskRunner

        monkeypatch.setattr(
            "dlhelper.credential_store.verify_baidu_login", lambda b, s: (True, "ok")
        )
        monkeypatch.setattr(
            "dlhelper.credential_store.save_baidu_login", lambda b, s: (True, "ok")
        )
        from dlhelper.tray import TrayApp

        # 真实链路：面板跑在托盘进程里，状态要落到托盘提示区
        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        panel = _panel(app, runner=runner, tray=tray)
        fired = threading.Event()

        def on_status(text: str) -> None:
            if "百度登录态已保存" in tray.tray.toolTip():
                fired.set()

        panel.status_changed.connect(on_status)
        panel.bduss_edit.setText("BDUSS=abc")
        panel.stoken_edit.setText("STOKEN=def")
        panel._on_save()

        deadline = 60
        for _ in range(deadline):
            app.processEvents()
            if fired.wait(0.05):
                break
        assert fired.is_set(), (
            "后台验证的结果没有回到界面：托盘提示停在 "
            f"{tray.tray.toolTip()!r}（用户会看到一直「正在验证…」）"
        )
        assert "已保存" in panel.status_text()
        runner.shutdown(wait=True)
        panel.close()
        tray._on_quit()
