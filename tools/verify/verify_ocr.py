"""端到端验证 OCR：生成一张含分享链接的图，识别后提取。"""
import os
import sys
from pathlib import Path

os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 用 PIL 画一张模拟"资源站截图"
from PIL import Image, ImageDraw, ImageFont

out = Path("_research/ocr_test")
out.mkdir(parents=True, exist_ok=True)
img_path = out / "share_screenshot.png"

W, H = 760, 260
img = Image.new("RGB", (W, H), "white")
draw = ImageDraw.Draw(img)

font = None
for candidate in (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\arial.ttf",
):
    if Path(candidate).exists():
        try:
            font = ImageFont.truetype(candidate, 22)
            break
        except Exception:
            continue
if font is None:
    font = ImageFont.load_default()

lines = [
    "我用夸克网盘给你分享了「4K电影合集」",
    "点击链接或复制整段内容打开夸克APP",
    "链接：https://pan.quark.cn/s/9f8e7d6c5b4a",
    "提取码：k7m2",
]
y = 30
for line in lines:
    draw.text((30, y), line, fill="black", font=font)
    y += 48

img.save(img_path)
print(f"测试图已生成: {img_path} ({img_path.stat().st_size} bytes)")

# 识别
print("\n--- OCR 识别 ---")
import time
from dlhelper.ocr import ocr_image_text

t0 = time.time()
try:
    text = ocr_image_text(str(img_path))
    print(f"耗时 {time.time()-t0:.1f}s")
    print("识别文本:")
    for line in text.splitlines():
        print("  |", line)
except Exception as exc:
    print("OCR 失败:", exc)
    raise SystemExit(1)

# 提取
print("\n--- 提取链接 ---")
from dlhelper.extract import extract_from_image

result = extract_from_image(str(img_path))
if result.ok:
    for item in result.items:
        print(f"✅ {item}")
        print(f"   key={item.key}  password={item.password!r}")
else:
    print("❌", result.reason)
    raise SystemExit(1)

expected_key = "9f8e7d6c5b4a"
expected_pwd = "k7m2"
ok = result.items[0].key == expected_key and result.items[0].password == expected_pwd
print(f"\n{'✅' if ok else '❌'} 与预期一致（key={expected_key}, pwd={expected_pwd}）")
raise SystemExit(0 if ok else 1)
