"""生成应用图标：Fluent 风格圆角方块 + 下载箭头 + 托盘底座。

产出：
  assets/icon.ico      多尺寸 ico（打包与 Windows 任务栏用）
  assets/icon.png      1024px 主图
  assets/icon_NN.png   各档 png（检查小尺寸可读性）

设计要点（对齐 Ghost Downloader 的 Fluent 语言）：
- 圆角方块，圆角半径约边长 22%，Fluent 图标多为这种「软方」
- 主色取 theme.LIGHT.accent = #0078D7，与界面主色一致
- 图形纯白，四倍超采样后缩放，边缘才干净
- 箭头与托盘之间留出呼吸空间，小尺寸下才不会糊成一团
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ACCENT_TOP = (0x1B, 0x8A, 0xE8)
ACCENT_BOTTOM = (0x00, 0x5A, 0x9E)
WHITE = (255, 255, 255, 255)

SS = 4  # 超采样倍数


def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def vertical_gradient(size, top, bottom):
    """竖直渐变，逐行画线；比逐像素快很多。"""
    grad = Image.new("RGB", (1, size), top)
    px = grad.load()
    for y in range(size):
        px[0, y] = lerp(top, bottom, y / max(1, size - 1))
    return grad.resize((size, size), Image.NEAREST)


def rounded_mask(size, radius):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def build(size: int = 1024) -> Image.Image:
    w = size * SS
    radius = int(w * 0.225)

    body = vertical_gradient(w, ACCENT_TOP, ACCENT_BOTTOM).convert("RGBA")
    body.putalpha(rounded_mask(w, radius))

    # 顶部高光：很淡的白，Fluent 常见做法
    gloss = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gloss)
    gh = int(w * 0.40)
    for y in range(gh):
        a = int(34 * (1 - y / gh) ** 2)
        gd.line([(0, y), (w, y)], fill=(255, 255, 255, a))
    gloss.putalpha(
        Image.composite(gloss.getchannel("A"), Image.new("L", (w, w), 0), rounded_mask(w, radius))
    )
    body = Image.alpha_composite(body, gloss)

    art = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    d = ImageDraw.Draw(art)
    cx = w / 2

    # 箭头：一个整体的下箭头，避免箭杆与三角之间出现缝隙
    stem_w = w * 0.155
    stem_top = w * 0.245
    shoulder = w * 0.545      # 三角开始处
    head_half = w * 0.255     # 三角半宽
    tip_y = w * 0.700         # 箭尖

    half = stem_w / 2
    # 先画三角
    d.polygon(
        [(cx - head_half, shoulder), (cx + head_half, shoulder), (cx, tip_y)],
        fill=WHITE,
    )
    # 再画箭杆，圆头，与三角重叠 2% 消除接缝
    d.rounded_rectangle(
        [cx - half, stem_top, cx + half, shoulder + w * 0.02],
        radius=half, fill=WHITE,
    )

    # 托盘底座：圆头横杠，与箭尖留出空隙
    tray_w = w * 0.53
    tray_h = w * 0.105
    tray_bottom = w * 0.840
    d.rounded_rectangle(
        [cx - tray_w / 2, tray_bottom - tray_h, cx + tray_w / 2, tray_bottom],
        radius=tray_h / 2, fill=WHITE,
    )

    return Image.alpha_composite(body, art).resize((size, size), Image.LANCZOS)


def main() -> None:
    out = Path("assets")
    out.mkdir(parents=True, exist_ok=True)

    master = build(1024)
    master.save(out / "icon.png")

    for s in (256, 128, 64, 48, 32, 16):
        master.resize((s, s), Image.LANCZOS).save(out / f"icon_{s}.png")

    master.save(
        out / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    print("生成完成:")
    for p in sorted(out.glob("icon*")):
        print(f"  {p}  {p.stat().st_size} B")


if __name__ == "__main__":
    main()