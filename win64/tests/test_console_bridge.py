"""回归：单包 exe 的控制台处理（CLI 输出 / 托盘藏窗）。

背景（实测 2026-12-11，见 docs/decisions-packaging-refactor.md F7/F9）：

合并成单包后 `DownloadHelper.exe` 要同时当托盘和命令行用。
先后试了两条路，第一条**被实测否决**：

1. `console=False`（PE Subsystem=2，GUI）+ AttachConsole —— 不可行
   - Windows 的 cmd/PowerShell **不等待 GUI 子系统进程**：提示符先返回，
     输出后到，和下一行提示符挤在一起（用户截图实证：提示符和 usage 挤在一行）
   - AttachConsole 还会 FreeConsole 掉已继承的重定向句柄，`> log.txt` 丢输出
   - 这是子系统语义，不是代码问题
2. `console=True`（PE Subsystem=3）+ 托盘模式 detach —— 可行
   - CLI 模式无需任何处理，父进程正常等待、正常收输出
   - 托盘模式 ShowWindow(SW_HIDE) + FreeConsole，实测 Qt 正常

下面这些测试锁的就是第 2 条，防止有人「优化」回第 1 条。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from dlhelper import console_bridge


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


class TestSpecUsesConsoleSubsystem:
    """spec 里托盘入口必须是 console=True。

    这条是整个方案的根：改成 False 就又回到「PowerShell 不等待」的坑。
    """

    def test_tray_exe_is_console(self):
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        # 找到 name="DownloadHelper" 那个 EXE(...) 块
        idx = spec.find('name="DownloadHelper"')
        assert idx != -1, "spec 里找不到 DownloadHelper 的 EXE 定义"
        block = spec[idx: idx + 900]
        assert "console=True" in block, (
            "托盘入口不是 console=True。"
            "console=False 时 Windows 不等待进程，--cli 的输出会和提示符挤在一起"
        )
        assert "console=False" not in block, (
            "同一个 EXE 块里同时出现了 console=True 和 console=False，后者会覆盖"
        )

    def test_console_bridge_is_bundled(self):
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        assert '"dlhelper.infra.console_bridge"' in spec, (
            "hiddenimports 缺 console_bridge，打包后 --cli 会 ImportError"
        )


class TestDetachForGui:
    """托盘模式必须能安全脱离控制台。"""

    def test_detach_hides_then_frees(self, monkeypatch):
        """顺序必须是先隐藏再 FreeConsole，否则窗口会闪一下。"""
        calls: list[str] = []

        class FakeK32:
            @staticmethod
            def GetConsoleWindow():
                return 12345

            @staticmethod
            def FreeConsole():
                calls.append("FreeConsole")
                return 1

        class FakeUser32:
            @staticmethod
            def ShowWindow(hwnd, cmd):
                calls.append(f"ShowWindow({cmd})")
                return 1

        import ctypes

        def fake_windll(name, **k):
            return FakeK32() if "kernel32" in name else FakeUser32()

        monkeypatch.setattr(ctypes, "WinDLL", fake_windll)

        console_bridge.detach_console_for_gui()

        assert calls == ["ShowWindow(0)", "FreeConsole"], (
            f"调用顺序是 {calls}；必须先 SW_HIDE 再 FreeConsole，"
            "反了会留下一个闪一下就消失的控制台窗口"
        )

    def test_detach_clears_stdout(self, monkeypatch):
        """脱离后 stdout 指向失效句柄，必须置空，否则后续 print 会炸。"""
        class FakeK32:
            @staticmethod
            def GetConsoleWindow():
                return 1

            @staticmethod
            def FreeConsole():
                return 1

        import ctypes

        monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: FakeK32())
        console_bridge.detach_console_for_gui()

        assert console_bridge.sys.stdout is None
        assert console_bridge.sys.stderr is None


class TestNeverAttachConsole:
    """AttachConsole 这条路已被实测否决，代码里不应再出现。"""

    def test_no_attach_console_call(self):
        src = (repo_root() / "win64/dlhelper/infra/console_bridge.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        offenders = [
            f"line {n.lineno}"
            for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and n.attr == "AttachConsole"
        ]
        assert not offenders, (
            f"console_bridge 里还在调 AttachConsole（{offenders}）。"
            "实测它会 FreeConsole 掉已继承的重定向句柄，且 GUI 子系统下父进程不等待"
        )


class TestTrayMainDispatch:
    """--cli 必须最先判断，且 GUI 路径要 detach。"""

    def _src(self) -> str:
        return (repo_root() / "win64" / "tray_main.py").read_text(encoding="utf-8")

    def test_cli_checked_first(self):
        src = self._src()
        cli_pos = src.find('argv[0] == "--cli"')
        doctor_pos = src.find('"--doctor" in sys.argv')
        assert cli_pos != -1, "tray_main 没有处理 --cli"
        assert cli_pos < doctor_pos, (
            "--cli 的判断排在 --doctor 之后；子命令里含 --doctor 时会被抢走"
        )

    def test_gui_path_detaches_console(self):
        src = self._src()
        assert "detach_console_for_gui" in src, (
            "GUI 路径没有调用 detach_console_for_gui，"
            "双击启动时会留着一个黑窗"
        )

    def test_detach_happens_before_qt_import(self):
        """detach 必须在导入 Qt 之前，否则会留下孤儿控制台窗口。"""
        src = self._src()
        detach_pos = src.find("detach_console_for_gui()")
        # Qt 相关的导入都在 main() 之后的分支里
        tray_import = src.find("from dlhelper.tray import TrayApp")
        assert detach_pos != -1 and tray_import != -1
        assert detach_pos < tray_import, (
            "detach_console_for_gui 在导入 Qt 之后才调用，会留下孤儿控制台窗口"
        )


class TestCliEntryStillWorks:
    def test_cli_help_mentions_both_netdisks(self, capsys):
        from dlhelper.cli import main as cli_main

        with pytest.raises(SystemExit) as exc:
            cli_main(["--help"])
        assert exc.value.code == 0

        out = capsys.readouterr().out
        assert "夸克" in out
        assert "百度" in out
        assert "Baidu" in out, "缺少 ASCII 标识，release.yml 自检会误报"
