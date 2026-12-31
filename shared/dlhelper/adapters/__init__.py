from __future__ import annotations
from pathlib import Path as _Path
_win64_adapters = _Path(__file__).resolve().parents[3] / "win64" / "dlhelper" / "adapters"
if _win64_adapters.is_dir() and str(_win64_adapters) not in __path__:
    __path__.append(str(_win64_adapters))
