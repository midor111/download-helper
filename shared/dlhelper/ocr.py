from __future__ import annotations
import sys
from pathlib import Path
from typing import Any
_api: Any = None
_load_error: str = ""
_api_lock: Any = None
_LANG = "chi_sim+eng"
def tessdata_dir() -> Path | None:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        candidates.append(Path(meipass) / "assets" / "tessdata")
    here = Path(__file__).resolve()
    candidates.append(here.parents[2] / "assets" / "tessdata")  # src/dlhelper -> 仓库根
    candidates.append(here.parent / "assets" / "tessdata")
    for path in candidates:
        if path.is_dir() and any(path.glob("*.traineddata")):
            return path
    return None
def _lock():
    global _api_lock
    if _api_lock is None:
        import threading
        _api_lock = threading.Lock()
    return _api_lock
def _load_engine() -> Any:
    global _api, _load_error
    if _api is not None:
        return _api
    if _load_error:
        raise RuntimeError(_load_error)
    try:
        import tesserocr  # type: ignore
    except ImportError as exc:
        _load_error = (
            "未安装 OCR 依赖，请运行：uv add tesserocr"
            f"（原因：{exc}）"
        )
        raise RuntimeError(_load_error) from exc
    data_dir = tessdata_dir()
    if data_dir is None:
        _load_error = (
            "找不到 tessdata 语言包。需要 assets/tessdata/chi_sim.traineddata"
            " 与 eng.traineddata（见 docs/decisions-packaging-refactor.md）"
        )
        raise RuntimeError(_load_error)
    try:
        _api = tesserocr.PyTessBaseAPI(
            path=str(data_dir),
            lang=_LANG,
            psm=tesserocr.PSM.AUTO,
        )
    except Exception as exc:  # noqa: BLE001
        _load_error = f"Tesseract 初始化失败：{exc}"
        raise RuntimeError(_load_error) from exc
    return _api
def ocr_image_text(path: str | Path) -> str:
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"图片不存在：{file_path}")
    api = _load_engine()
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(f"缺少 Pillow，无法读图：{exc}") from exc
    try:
        image = Image.open(file_path).convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"图片打不开：{exc}") from exc
    with _lock():
        api.SetImage(image)
        text = api.GetUTF8Text() or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return chr(10).join(lines)
