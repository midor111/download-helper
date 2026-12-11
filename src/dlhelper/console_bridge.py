"""控制台处理：CLI 要输出，托盘要藏窗。

背景（2026-12-11 实测，见 docs/decisions-packaging-refactor.md F7/F9）：

合并成单包后，`DownloadHelper.exe` 同时承担两个角色：
双击 = 托盘常驻（不能有黑窗），`--cli` = 命令行（必须有输出）。

先后试过两条路，第一条是错的：

**错误方案：windowed + AttachConsole**
- `console=False` 打包（PE Subsystem = 2，GUI）
- 实测：**Windows 的 cmd/PowerShell 不等待 GUI 子系统进程**
  → 提示符立刻返回，输出随后追加，和下一行提示符挤在一起
  （用户截图实证：提示符 `PS ...>` 和 `usage: dl-helper` 挤在同一行）
- 且 `AttachConsole` 会 FreeConsole 掉已继承的重定向句柄，
  `> log.txt` 的输出会丢
- 结论：**不可行**，不是细节问题，是子系统语义决定的

**正确方案：console + 按需 detach**
- `console=True` 打包（PE Subsystem = 3，Console）
- CLI 模式：什么都不用做，PowerShell 正常等待（实测耗时 1338ms，输出有序）
- 托盘模式：`ShowWindow(SW_HIDE)` + `FreeConsole()` 脱离，
  实测 Qt 仍能正常初始化、窗口正常显示、干净退出
- 代价：双击时可能闪一下控制台（取决于启动方式），用 SW_HIDE 尽量压掉

所以本模块的主函数是 `detach_console_for_gui()`，不是 attach。
"""

from __future__ import annotations

import os
import sys


def _kernel32():
    import ctypes

    return ctypes.WinDLL("kernel32", use_last_error=True)


def has_console() -> bool:
    """当前进程是否挂着一个控制台窗口。"""
    try:
        return bool(_kernel32().GetConsoleWindow())
    except Exception:
        return False


def detach_console_for_gui() -> bool:
    """托盘模式：把控制台窗口藏起来并脱离。

    必须在 **Qt 初始化之前** 调用。实测顺序反了会留下一个孤儿控制台窗口。

    返回 True 表示成功脱离（或本来就没有控制台）。
    """
    try:
        import ctypes

        k32 = _kernel32()
        hwnd = k32.GetConsoleWindow()
        if hwnd:
            # 先藏再脱离：只 FreeConsole 的话，窗口会闪一下才消失
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.ShowWindow(hwnd, 0)  # SW_HIDE
            except Exception:
                pass
            k32.FreeConsole()
        # 脱离后 stdout/stderr 指向已失效的句柄，置空避免后续写入报错
        sys.stdout = None
        sys.stderr = None
        return True
    except Exception:
        return False


def cli_ready() -> bool:
    """CLI 模式：确认能输出。

    console 子系统下这是恒真的——真正的 stdout 由父进程（cmd/PowerShell）
    在启动时就接好了，不需要我们做任何事。

    保留这个函数是为了在「既没有控制台也没有重定向」的极端情况下兜底
    （比如被某个不传句柄的启动器拉起）。
    """
    if sys.stdout is not None:
        return True
    # 没有控制台也没有重定向：写到临时文件，至少结果能拿到
    import tempfile

    path = os.path.join(tempfile.gettempdir(), f"dlhelper_cli_{os.getpid()}.log")
    try:
        handle = open(path, "w", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        return False
    sys.stdout = handle
    sys.stderr = handle
    os.environ["DLHELPER_CLI_LOG"] = path
    return True


def cli_log_path() -> str:
    """如果输出被兜底到临时文件，返回那个路径；否则空串。"""
    return os.environ.get("DLHELPER_CLI_LOG", "")
