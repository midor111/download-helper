"""从 Ghost Downloader 截图里采样真实配色，用于精确复刻。"""
import sys
from pathlib import Path
from collections import Counter

from PIL import Image

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

img = Image.open("_research/ghost_ui/ghost_main.png").convert("RGB")
w, h = img.size
print(f"尺寸: {w}x{h}")

def hexof(rgb):
    return "#{:02X}{:02X}{:02X}".format(*rgb)

# 关键采样点
points = {
    "顶部标题栏": (400, 22),
    "左侧侧边栏": (35, 300),
    "侧边栏选中项": (36, 78),
    "页面背景": (600, 500),
    "卡片背景(任务行)": (400, 250),
    "卡片背景(完成行)": (400, 360),
    "主按钮蓝色": (106, 77),
    "搜索框": (450, 22),
    "进度条蓝色": (700, 235),
    "文字区域": (200, 410),
}
print("\n--- 采样 ---")
for name, (x, y) in points.items():
    if 0 <= x < w and 0 <= y < h:
        print(f"  {name:16s} ({x},{y}) = {hexof(img.getpixel((x, y)))}")

# 统计最常见的颜色
print("\n--- 全图最常见颜色 Top 12 ---")
small = img.resize((240, 260))
counts = Counter(small.getdata())
for rgb, cnt in counts.most_common(12):
    pct = cnt / (240 * 260) * 100
    print(f"  {hexof(rgb)}  {pct:5.1f}%")

# 蓝色系提取
print("\n--- 蓝色系（主色调）---")
blues = [(rgb, c) for rgb, c in counts.items() if rgb[2] > rgb[0] + 40 and rgb[2] > 100]
blues.sort(key=lambda x: -x[1])
for rgb, cnt in blues[:6]:
    print(f"  {hexof(rgb)}  {cnt} px")
