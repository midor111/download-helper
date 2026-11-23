"""截图 Ghost Downloader 的真实界面，用于对照设计。

它已经在运行（进程 Ghost-Downloader-3.exe），直接抓窗口即可。
"""
from __future__ import annotations

import ctypes
import sys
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

# 找窗口
hwnds = []
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

def callback(hwnd, lparam):
    length = user32.GetWindowTextLengthW(hwnd)
    if length > 0:
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if "Ghost" in title or "Downloader" in title:
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            hwnds.append((hwnd, title, w, h))
    return True

user32.EnumWindows(EnumWindowsProc(callback), 0)
print(f"找到 {len(hwnds)} 个窗口")
for hwnd, title, w, h in hwnds:
    print(f"  hwnd={hwnd} title={title!r} size={w}x{h}")

if not hwnds:
    print("没有找到 Ghost Downloader 窗口，可能已关闭")
    raise SystemExit(1)

hwnd, title, w, h = max(hwnds, key=lambda x: x[2] * x[3])
print(f"\n截图目标: {title} ({w}x{h})")

# PrintWindow 抓取
from ctypes import windll

user32.SetForegroundWindow(hwnd)
import time
time.sleep(0.5)

hwnd_dc = user32.GetWindowDC(hwnd)
mfc_dc = gdi32.CreateCompatibleDC(hwnd_dc)
bitmap = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
gdi32.SelectObject(mfc_dc, bitmap)

# PW_RENDERFULLCONTENT = 2
result = user32.PrintWindow(hwnd, mfc_dc, 2)
print(f"PrintWindow result: {result}")

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]

bmi = BITMAPINFOHEADER()
bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
bmi.biWidth = w
bmi.biHeight = -h
bmi.biPlanes = 1
bmi.biBitCount = 32
bmi.biCompression = 0

buf = ctypes.create_string_buffer(w * h * 4)
lines = gdi32.GetDIBits(mfc_dc, bitmap, 0, h, buf, ctypes.byref(bmi), 0)
print(f"GetDIBits lines: {lines}")

from PIL import Image

img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1)
path = OUT / "ghost_downloader.png"
img.convert("RGB").save(path)
print(f"saved: {path} ({path.stat().st_size} bytes)")

gdi32.DeleteObject(bitmap)
gdi32.DeleteDC(mfc_dc)
user32.ReleaseDC(hwnd, hwnd_dc)
