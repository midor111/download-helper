from __future__ import annotations
import os
import sys
def _kernel32():
    import ctypes
    return ctypes.WinDLL("kernel32", use_last_error=True)
def has_console() -> bool:
    try:
        return bool(_kernel32().GetConsoleWindow())
    except Exception:
        return False
def detach_console_for_gui() -> bool:
    try:
        import ctypes
        k32 = _kernel32()
        hwnd = k32.GetConsoleWindow()
        if hwnd:
            try:
                ctypes.WinDLL("user32", use_last_error=True).ShowWindow(hwnd, 0)
            except Exception:
                pass
            k32.FreeConsole()
        sys.stdout = None
        sys.stderr = None
        return True
    except Exception:
        return False
def cli_ready() -> bool:
    if sys.stdout is not None:
        return True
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
    return os.environ.get("DLHELPER_CLI_LOG", "")
