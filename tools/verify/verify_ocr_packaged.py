"""验证 OCR 是否被裁剪参数破坏。"""
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

img = Path("_research/ocr_test/share_screenshot.png")
print("test image exists:", img.exists())

from dlhelper.ocr import ocr_image_text

try:
    text = ocr_image_text(str(img))
    print("OCR OK")
    print("识别结果:")
    for line in text.splitlines():
        print("  |", line)
    from dlhelper.extract import extract_from_image
    r = extract_from_image(str(img))
    if r.ok:
        print("提取:", r.items[0])
    else:
        print("提取失败:", r.reason)
except Exception as exc:
    print("OCR FAILED:", type(exc).__name__, exc)
    raise SystemExit(1)
