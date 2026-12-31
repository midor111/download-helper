from __future__ import annotations
from pathlib import Path as _Path
_win64_app = _Path(__file__).resolve().parents[3] / "win64" / "dlhelper" / "app"
if _win64_app.is_dir() and str(_win64_app) not in __path__:
    __path__.append(str(_win64_app))
from dlhelper.app.parse import parse_share
__all__ = ["parse_share"]
