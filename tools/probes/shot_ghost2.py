"""把 Ghost Downloader 主窗口还原并截图，用于对照学习它的界面风格。"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
OUT = Path("_research/ghost_ui")
OUT.mkdir(parents=True, exist_ok=True)

# 1) 找到所有 Ghost 窗口，把最小的还原 + 显示
found = []
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

def cb(hwnd, lparam):
    n = user32.GetWindowTextLengthW(hwnd)
    if n > 0:
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if "Ghost" in buf.value:
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            found.append((hwnd, buf.value, rect.right - rect.left, rect.bottom - rect.top))
    return True

user32.EnumWindows(EnumWindowsProc(cb), 0)
print("窗口:", found)

# 2) 还原所有非最小化的候选
for hwnd, title, w, h in found:
    SW_RESTORE = 9
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        print(f"  还原窗口 {title}")
user32.ShowWindow(found[-1][0], 5)  # SW_SHOW
time.sleep(1.2)

# 3) 重新取尺寸
target = None
best = 0
for hwnd, title, w, h in found:
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    cw, ch = rect.right - rect.left, rect.bottom - rect.top
    if cw * ch > best:
        best = cw * ch
        target = (hwnd, title, cw, ch, rect)

if not target:
    print("找不到窗口")
    raise SystemExit(1)

hwnd, title, w, h, rect = target
print(f"\n目标: {title}  {w}x{h}  at ({rect.left},{rect.top})")

user32.SetForegroundWindow(hwnd)
time.sleep(0.8)

# 4) PrintWindow 抓取
hwnd_dc = user32.GetWindowDC(hwnd)
mfc = gdi32.CreateCompatibleDC(hwnd_dc)
bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
gdi32.SelectObject(mfc, bmp)
ok = user32.PrintWindow(hwnd, mfc, 2)
print("PrintWindow:", ok)

class BIH(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]

bmi = BIH()
bmi.biSize = ctypes.sizeof(BIH)
bmi.biWidth = w
bmi.biHeight = -h
bmi.biPlanes = 1
bmi.biBitCount = 32

buf = ctypes.create_string_buffer(w * h * 4)
lines = gdi32.GetDIBits(mfc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
print("lines:", lines)

from PIL import Image
img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
p = OUT / "ghost_main.png"
img.save(p)
print(f"saved: {p} ({p.stat().st_size} bytes)")

gdi32.DeleteObject(bmp)
gdi32.DeleteDC(mfc)
user32.ReleaseDC(hwnd, hwnd_dc)
