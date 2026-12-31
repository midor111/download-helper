from __future__ import annotations
import os
from pathlib import Path
LOCK_NAME = "dlhelper-single-instance"
class InstanceLock:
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
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.CreateMutexW(None, False, self.name)
            if not handle:
                return True
            self._handle = handle
            return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
        except (AttributeError, OSError):
            pass
        try:
            self._file = Path.home() / ".dlhelper" / "instance.lock"
            self._file.parent.mkdir(parents=True, exist_ok=True)
            if self._file.exists():
                try:
                    pid = int(self._file.read_text(encoding="utf-8").strip() or 0)
                except (OSError, ValueError):
                    pid = 0
                if pid and pid != os.getpid() and _pid_alive(pid):
                    return False
            self._file.write_text(str(os.getpid()), encoding="utf-8")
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
def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False
def activate_existing() -> bool:
    try:
        marker = Path.home() / ".dlhelper" / "activate.signal"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(os.getpid()), encoding="utf-8")
        return True
    except OSError:
        return False
