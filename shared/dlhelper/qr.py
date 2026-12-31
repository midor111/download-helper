from __future__ import annotations
from pathlib import Path
_UPSCALE = (1, 3, 6)
_INVERT = (False, True)
def _load_image(path: Path):
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        return Image.open(path).convert("RGB")
    except Exception:
        return None
def decode_qr_texts(path: str | Path) -> list[str]:
    file_path = Path(path)
    if not file_path.exists():
        return []
    try:
        import zxingcpp
    except ImportError:
        return []
    image = _load_image(file_path)
    if image is None:
        return []
    found: list[str] = []
    for inverted in _INVERT:
        base = image
        if inverted:
            from PIL import ImageOps
            base = ImageOps.invert(image)
        for scale in _UPSCALE:
            candidate = base
            if scale != 1:
                candidate = base.resize(
                    (base.width * scale, base.height * scale)
                )
            for text in _detect(zxingcpp, candidate):
                if text and text not in found:
                    found.append(text)
            if found:
                return found
    return found
def _detect(zxingcpp, image) -> list[str]:
    try:
        results = zxingcpp.read_barcodes(image)
    except Exception:
        return []
    texts: list[str] = []
    for result in results:
        text = getattr(result, "text", "")
        if text:
            texts.append(str(text))
    return texts
