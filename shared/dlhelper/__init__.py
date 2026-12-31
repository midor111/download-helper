from __future__ import annotations
import os as _os
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
for _extra in (
    _os.path.join(_ROOT, "win64", "dlhelper"),
    _os.path.join(_ROOT, "android", "python", "dlhelper"),
):
    if _os.path.isdir(_extra) and _extra not in __path__:
        __path__.append(_extra)
