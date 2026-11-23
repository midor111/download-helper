"""生成「优化前 / 优化后」对照图，方便人工一眼确认改动。"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

OUT = Path("docs/images")
GHOST = Path("_research/ghost_ui/ghost_main.png")
AFTER = OUT / "picker_all_selected.png"

if not AFTER.exists():
    print("缺少优化后截图")
    raise SystemExit(1)

font = None
for c in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\arial.ttf"):
    if Path(c).exists():
        try:
            font = ImageFont.truetype(c, 20)
            break
        except Exception:
            pass
if font is None:
    font = ImageFont.load_default()

# 目标宽度统一
W = 700
after = Image.open(AFTER).convert("RGB")
after = after.resize((W, int(after.height * W / after.width)), Image.LANCZOS)

panels = []
titles = []

if GHOST.exists():
    ghost = Image.open(GHOST).convert("RGB")
    # 只取上半部分（任务列表区域最具代表性）
    ghost = ghost.crop((0, 0, ghost.width, min(ghost.height, 520)))
    ghost = ghost.resize((W, int(ghost.height * W / ghost.width)), Image.LANCZOS)
    panels.append(ghost)
    titles.append("Ghost Downloader（参考对象）")

panels.append(after)
titles.append("Download Helper（优化后）")

H = max(p.height for p in panels) + 52
total_w = W * len(panels) + 20 * (len(panels) + 1)
canvas = Image.new("RGB", (total_w, H + 20), "#E8E8E8")
draw = ImageDraw.Draw(canvas)

x = 20
for title, panel in zip(titles, panels):
    draw.text((x + 6, 8), title, fill="#202020", font=font)
    canvas.paste(panel, (x, 44))
    draw.rectangle([x - 1, 43, x + W, 44 + panel.height], outline="#BBBBBB")
    x += W + 20

out = OUT / "compare_ui.png"
canvas.save(out)
print(f"saved: {out} ({out.stat().st_size} bytes, {canvas.width}x{canvas.height})")
