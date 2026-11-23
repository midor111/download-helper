"""单实例锁：防止重复双击 exe 打开多个进程。

为什么需要：
双击 exe 两次会启动两个托盘进程，两个都在监听剪贴板，
用户会看到两个图标、复制一次链接触发两次下载，很容易以为程序坏了。

做法：
用一个本地命名互斥量（Windows）或文件锁（跨平台兜底）。
第二个实例启动时，尝试通知已有实例把窗口显示出来，然后自己退出。
"""

from __future__ import annotations

import sys
from pathlib import Path

LOCK_NAME = "dlhelper-single-instance"


class InstanceLock:
    """单实例锁。with 语句使用。"""

    def __init__(self, name: str = LOCK_NAME) -> None:
        self.name = name
        self._handle = None
        self._file = None
        self.acquired = False

    def __enter__(self) -> "InstanceLock":
        self.acquired = self._acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()

    def _acquire(self) -> bool:
        # Windows 优先用命名互斥量
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.windll.kernel32
            ERROR_ALREADY_EXISTS = 183
            handle = kernel32.CreateMutexW(None, False, self.name)
            if not handle:
                return True  # 拿不到就放行，不阻塞用户使用
            if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
                self._handle = handle
                return False
            self._handle = handle
            return True
        except (AttributeError, OSError):
            pass

        # 兜底：文件锁
        try:
            self._file = Path.home() / ".dlhelper" / "instance.lock"
            self._file.parent.mkdir(parents=True, exist_ok=True)
            if self._file.exists():
                try:
                    pid = int(self._file.read_text(encoding="utf-8").strip() or 0)
                except (OSError, ValueError):
                    pid = 0
                if pid and pid != _current_pid() and _pid_alive(pid):
                    return False
            self._file.write_text(str(_current_pid()), encoding="utf-8")
            return True
        except OSError:
            return True

    def release(self) -> None:
        try:
            if self._handle is not None:
                import ctypes

                ctypes.windll.kernel32.CloseHandle(self._handle)
                self._handle = None
        except (AttributeError, OSError):
            pass
        try:
            if self._file is not None and self._file.exists():
                self._file.unlink()
                self._file = None
        except OSError:
            pass


def _current_pid() -> int:
    import os

    return os.getpid()


def _pid_alive(pid: int) -> bool:
    try:
        import os

        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def activate_existing() -> bool:
    """尝试唤起已运行的实例的主窗口。

    通过向它写一个信号文件实现；已有实例的定时器会检测到并显示窗口。
    返回是否成功发出信号。
    """
    try:
        marker = Path.home() / ".dlhelper" / "activate.signal"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(_current_pid()), encoding="utf-8")
        return True
    except OSError:
        return False
