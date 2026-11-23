"""从 Ghost Downloader 的 resources.rcc 里提取 QML/QSS 资源，用于研究它的界面风格。

.rcc 是 Qt 的资源包格式（用 rcc 编译）。Python 侧没有现成读取库，
但 rcc 内部是「路径表 + 数据块」的结构，可以按已知格式粗暴扫描出
可读的资源清单与其中的文本内容。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

RCC = Path(r"E:\Application\Downloadtools\Ghost Downloader\app\assets\resources.rcc")
data = RCC.read_bytes()
print(f"rcc size: {len(data)} bytes")

# Qt rcc 里路径是 UTF-16BE 编码并以 \0 结尾，扫描出可能的资源路径
paths: list[str] = []
i = 0
n = len(data)
while i < n - 8:
    # 检测一串 UTF-16BE 可打印字符
    start = i
    chars = []
    while i < n - 1:
        ch = (data[i] << 8) | data[i + 1]
        if ch == 0:
            break
        if 32 <= ch < 0x3000 or ch > 0x4e00:
            chars.append(chr(ch))
            i += 2
        else:
            chars = []
            break
    if len(chars) >= 5:
        text = "".join(chars)
        if any(text.endswith(ext) for ext in (".qml", ".qss", ".js", ".ttf", ".png", ".svg", ".json", ".py")):
            paths.append(text)
        i = start + 2
    else:
        i = start + 2

uniq = sorted(set(paths))
print(f"发现资源路径 {len(uniq)} 条")
for p in uniq[:60]:
    print("  ", p)

out = Path("_research/ghost_ui")
out.mkdir(parents=True, exist_ok=True)
(out / "paths.txt").write_text("\n".join(uniq), encoding="utf-8")
print(f"\n清单已写入 {out/'paths.txt'}")
