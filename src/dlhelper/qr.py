"""图片里的二维码解码。

为什么单独一个模块（真实事故 2026-12-10）：
    用户在「从图片识别…」里选了一张分享截图，点完没有任何反应。
    那张图里是**二维码**，而当时整条链路只有 OCR（认文字），
    二维码在 OCR 眼里就是一坨黑白方块，识别出来的只有乱码
    （实测：同一张图上 OCR 返回 '??????'，二维码却明确指向
    https://pan.quark.cn/s/461684cceb53）。

设计取舍：
- 复用 OpenCV（rapidocr 已经把它带进来），不新增依赖，也不增加打包体积。
- 解码失败一律返回空列表，绝不抛异常：调用方要能继续走 OCR 兜底。
- 先试原图，再试放大/二值化/反色。手机截图里的二维码常常只有几十像素，
    直接解会失败，放大两三倍就成（实测 3 倍足够）。
"""

from __future__ import annotations

from pathlib import Path

# 小图放大的倍数：手机截图里的二维码经常只有 60~90 像素
_UPSCALE = (1, 3, 6)

# 反色的二维码（深底浅码）确实存在，多试一次几乎不花时间
_INVERT = (False, True)


def _normalize(data: object) -> str:
    """把解码结果统一成字符串：可能是 str，也可能是 bytes。"""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    if isinstance(data, str):
        return data
    return ""


def decode_qr_texts(path: str | Path) -> list[str]:
    """返回图片里所有二维码的内容（去重、保持出现顺序）。"""
    file_path = Path(path)
    if not file_path.exists():
        return []

    try:
        import cv2
    except ImportError:
        # 没装 OpenCV（命令行精简版）时静默跳过，交给 OCR 兜底
        return []

    image = cv2.imread(str(file_path))
    if image is None:
        # 中文路径在部分 opencv 版本上会 imread 返回 None，
        # 换用「二进制读 + 解码」再试一次。
        try:
            import numpy as np

            buffer = np.fromfile(str(file_path), dtype=np.uint8)
            image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        except Exception:
            return []
    if image is None:
        return []

    detector = cv2.QRCodeDetector()
    found: list[str] = []
    for inverted in _INVERT:
        base = cv2.bitwise_not(image) if inverted else image
        for scale in _UPSCALE:
            candidate = base
            if scale != 1:
                candidate = cv2.resize(
                    base, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST
                )
            texts = _detect(detector, candidate)
            for text in texts:
                if text and text not in found:
                    found.append(text)
            if found:
                # 已经拿到内容就不再放大，省时间
                return found
    return found


def _detect(detector, image) -> list[str]:
    """单张图上的解码，单码与多码都试一遍，任何异常都不外抛。"""
    texts: list[str] = []
    try:
        ok, decoded, _points, _extra = detector.detectAndDecodeMulti(image)
        if ok and decoded is not None:
            for item in decoded:
                text = _normalize(item)
                if text:
                    texts.append(text)
    except Exception:
        pass
    if texts:
        return texts
    try:
        data, _points, _extra = detector.detectAndDecode(image)
        text = _normalize(data)
        if text:
            texts.append(text)
    except Exception:
        pass
    return texts
