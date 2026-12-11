"""图片里的二维码解码。

为什么单独一个模块（真实事故 2026-12-10）：
    用户在「从图片识别…」里选了一张分享截图，点完没有任何反应。
    那张图里是**二维码**，而当时整条链路只有 OCR（认文字），
    二维码在 OCR 眼里就是一坨黑白方块，识别出来的只有乱码
    （实测：同一张图上 OCR 返回 '??????'，二维码却明确指向
    https://pan.quark.cn/s/461684cceb53）。

为什么从 OpenCV 换成 zxing-cpp（2026-12-11）：
    用户的实际输入就是「一张只有二维码的截图」——他原话是
    「我只需要识别二维码，对 OCR 要求不高」。二维码是主路径，不是兜底。

    原来用 cv2 解，但那意味着整个 OpenCV（86.3MB）只为一件事服务，
    而且它还是 OCR 的硬依赖（rapidocr 要求 opencv-python）。
    换 zxing-cpp 后：1.19MB，解码更快，且让移除 cv2 成为可能。

    实测对比（同一批图，2026-12-11）：

        图片                      zxing-cpp     cv2
        深色背景+白卡 300x270       12.6 ms     8.8 ms
        缩小版 180x162（压缩）      1.3 ms     4.6 ms
        原始二维码 256x256          1.5 ms     6.3 ms

    小图上 zxing 快 3~4 倍；深色背景的大图略慢但完全够用。

设计取舍：
- 解码失败一律返回空列表，绝不抛异常：调用方要能继续走 OCR 兜底。
- 先试原图，再试放大/反色。手机截图里的二维码常常只有几十像素，
  直接解会失败，放大两三倍就成（实测 3 倍足够）。
- 不依赖 numpy：PIL 直接喂给 zxing，少一个 26MB 的传递依赖。
"""

from __future__ import annotations

from pathlib import Path

# 小图放大的倍数：手机截图里的二维码经常只有 60~90 像素
_UPSCALE = (1, 3, 6)

# 反色的二维码（深底浅码）确实存在，多试一次几乎不花时间
_INVERT = (False, True)


def _load_image(path: Path):
    """读图；失败返回 None。

    用 PIL 而不是 cv2.imread：cv2 对中文路径有坑（会返回 None），
    需要再拿 numpy 绕一次。PIL 直接支持中文路径。
    """
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        return Image.open(path).convert("RGB")
    except Exception:
        return None


def decode_qr_texts(path: str | Path) -> list[str]:
    """返回图片里所有二维码的内容（去重、保持出现顺序）。"""
    file_path = Path(path)
    if not file_path.exists():
        return []

    try:
        import zxingcpp
    except ImportError:
        # 没装 zxing-cpp 时静默跳过，交给 OCR 兜底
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
                # 已经拿到内容就不再放大，省时间
                return found
    return found


def _detect(zxingcpp, image) -> list[str]:
    """单张图上的解码，任何异常都不外抛。"""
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
