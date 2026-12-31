from __future__ import annotations
import os
from pathlib import Path
def config_dir() -> Path:
    override = os.environ.get("DLHELPER_HOME")
    return Path(override) if override else Path.home() / ".dlhelper"
def _config_file() -> Path:
    base = config_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "ui.json"
def load_last_folder() -> str:
    import json
    path = _config_file()
    if not path.exists():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("last_folder") or "")
    except (json.JSONDecodeError, OSError):
        return ""
def save_last_folder(folder: str) -> None:
    import json
    if not folder:
        return
    path = _config_file()
    data: dict[str, object] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (json.JSONDecodeError, OSError):
            data = {}
    data["last_folder"] = folder
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
