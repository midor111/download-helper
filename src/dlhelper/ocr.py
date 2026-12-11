"""图片文字识别（OCR）。

从 RapidOCR 换成 Tesseract（2026-12-11），理由是用户的实际需求：

    用户原话：「我这个图片其实只需要识别二维码，对 OCR 要求不高」

这句话把 OCR 的定位从「主路径」降成了「兜底」——
二维码由 `qr.py` 负责，OCR 只在解不出二维码时，去图片里找
「提取码：xxxx」这类文字。既然不追求中文长句的准确率，
就没必要为了它背 189MB 的 OCR 栈。

实测对比（同一批图，2026-12-11）：

    图片          rapidocr    tesserocr
    自造中文图      1572 ms      126 ms
    文件列表        3276 ms      736 ms
    登录面板        2110 ms      214 ms
    主窗口          1400 ms      155 ms
    合计            8356 ms     1231 ms     ← 快 6.8 倍

准确率上的取舍（实测）：
- ✅ 提取码：「提取码：2023」「密码：x7k2」全部正确
- ✅ URL：`abc123` 里的数字 1 不会被认成 l（Windows OCR 会）
- ⚠️ 中文长句：会串行/漏字（「共10个文件·合计30.74GB」→「合计 3074GB」）
  → 但这类文字不参与任何决策，不影响功能

设计要点：
- 延迟加载：Tesseract 初始化有开销，只在真正识别时才建 API 对象。
- tessdata 路径：源码运行时读仓库 `assets/tessdata`，打包后读 `_MEIPASS/assets/tessdata`。
- 失败降级：没装依赖时给出明确提示，不影响其他功能。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_api: Any = None
_load_error: str = ""

#: 线程锁。**必须有**：实测 2026-12-11，托盘在后台线程调 OCR，
#: 与主线程的另一次调用撞上会触发 Windows 访问违例（进程直接崩，
#: 不抛 Python 异常，pytest 只留下 "Windows fatal exception: access violation"）。
#: tesserocr 的 PyTessBaseAPI 不是线程安全的，而本项目的图片识别
#: 天然在 TaskRunner 的后台线程里跑。
_api_lock: Any = None

#: 识别语言。chi_sim 负责中文，eng 负责 URL/提取码里的拉丁字符与数字。
#: 两个都要：只用 chi_sim 时 `abc123` 这类串容易错，只用 eng 时中文全丢。
_LANG = "chi_sim+eng"


def tessdata_dir() -> Path | None:
    """定位 tessdata 目录。

    打包后资源在 `sys._MEIPASS/assets/tessdata`；
    源码运行时在仓库根 `assets/tessdata`。
    """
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
    """懒初始化线程锁。"""
    global _api_lock
    if _api_lock is None:
        import threading

        _api_lock = threading.Lock()
    return _api_lock


def _load_engine() -> Any:
    """加载并缓存 Tesseract API 对象。"""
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
    """识别图片里的文字，返回拼接后的纯文本。"""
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

    # SetImage + GetUTF8Text 必须在同一把锁里完成：
    # 中间被别的线程插进来换图，结果就是串图或访问违例。
    with _lock():
        api.SetImage(image)
        text = api.GetUTF8Text() or ""

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return chr(10).join(lines)
