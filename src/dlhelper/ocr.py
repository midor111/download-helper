"""图片文字识别（OCR）。

按需求选择本地 RapidOCR（离线、免费、不把截图传给第三方）。
设计要点：
- 延迟加载：RapidOCR 首次初始化要几秒且占内存，只在真正识别时才加载。
- 失败降级：没装依赖时给出明确提示，不影响其他功能。
- 输出拼接：把识别出的所有文本行拼成一段，交给 extract 层去找链接。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

_engine: Any = None
_load_error: str = ""


def _load_engine() -> Any:
    """加载并缓存 RapidOCR 引擎。"""
    global _engine, _load_error
    if _engine is not None:
        return _engine
    if _load_error:
        raise RuntimeError(_load_error)

    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except ImportError:
        try:
            from rapidocr import RapidOCR  # type: ignore
        except ImportError as exc:
            _load_error = (
                "未安装 OCR 依赖，请运行：uv add rapidocr-onnxruntime"
                f"（原因：{exc}）"
            )
            raise RuntimeError(_load_error) from exc

    try:
        _engine = RapidOCR()
    except Exception as exc:  # noqa: BLE001
        _load_error = f"RapidOCR 初始化失败：{exc}"
        raise RuntimeError(_load_error) from exc
    return _engine


def ocr_image_text(path: str | Path) -> str:
    """识别图片里的文字，返回拼接后的纯文本。"""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"图片不存在：{file_path}")

    engine = _load_engine()
    result = engine(str(file_path))

    # RapidOCR 有两种返回形态：
    #   新版：(result, elapse)  其中 result = [[box, text, score], ...]
    #   旧版：直接返回 [[box, text, score], ...]
    lines: list[str] = []
    payload = result
    if isinstance(result, tuple):
        payload = result[0]

    if not payload:
        return ""

    for row in payload:
        if isinstance(row, (list, tuple)) and len(row) >= 2:
            text = row[1]
            if isinstance(text, str) and text.strip():
                lines.append(text.strip())

    return "\n".join(lines)


def is_available() -> tuple[bool, str]:
    """检查 OCR 是否可用，用于启动时提示。"""
    try:
        _load_engine()
        return True, ""
    except RuntimeError as exc:
        return False, str(exc)
