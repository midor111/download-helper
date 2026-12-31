from __future__ import annotations
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Iterable, Sequence
GHD_ENV = "DLHELPER_GHD"
_COMMON_GHD_PATHS = (
    r"C:\Program Files\Ghost Downloader\bin\ghd.exe",
    r"C:\Program Files (x86)\Ghost Downloader\bin\ghd.exe",
    r"D:\Program Files\Ghost Downloader\bin\ghd.exe",
    r"E:\Application\Downloadtools\Ghost Downloader\bin\ghd.exe",
)
ST_WAITING, ST_RUNNING, ST_PAUSED, ST_COMPLETED, ST_FAILED = (
    "waiting", "running", "paused", "completed", "failed",
)
TERMINAL_STATES = frozenset({ST_COMPLETED, ST_FAILED})
def _config_path() -> Path | None:
    local = os.environ.get("LOCALAPPDATA")
    path = Path(local) / "GhostDownloader" / "UserConfig.json" if local else None
    return path if path is not None and path.exists() else None
def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return {}
def _remembered_ghd() -> str:
    path = _config_path()
    return str(_read_json(path).get("ghd_path") or "") if path else ""
def remember_ghd_path(exe: str | Path) -> None:
    path = _config_path()
    if not path:
        return
    data = _read_json(path)
    data["ghd_path"] = str(exe)
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
def find_ghd() -> Path | None:
    env = os.environ.get(GHD_ENV)
    if env and Path(env).exists():
        return Path(env)
    found = shutil.which("ghd")
    if found:
        return Path(found)
    remembered = _remembered_ghd()
    if remembered and Path(remembered).exists():
        return Path(remembered)
    for candidate in _COMMON_GHD_PATHS:
        if Path(candidate).exists():
            remember_ghd_path(candidate)
            return Path(candidate)
    return None
class GhdError(Exception):
    def __init__(self, message: str, code: str = "", stderr: str = "") -> None:
        self.code = code
        self.stderr = stderr
        super().__init__(message)
class GhdNotFound(GhdError):
    pass
class Task:
    __slots__ = ("task_id", "name", "status", "progress", "file_size", "output_folder", "error")
    def __init__(self, task_id: str, name: str, status: str, progress: float = 0.0,
                 file_size: int = 0, output_folder: str = "", error: str | None = None) -> None:
        self.task_id = task_id
        self.name = name
        self.status = status
        self.progress = progress
        self.file_size = file_size
        self.output_folder = output_folder
        self.error = error
    @classmethod
    def from_json(cls, payload: dict) -> "Task":
        return cls(
            task_id=payload.get("taskId") or "",
            name=payload.get("name") or "",
            status=payload.get("status") or "",
            progress=float(payload.get("progress") or 0.0),
            file_size=int(payload.get("fileSize") or 0),
            output_folder=payload.get("outputFolder") or "",
            error=payload.get("error") or None,
        )
class ProbeResult:
    __slots__ = ("name", "file_size", "files")
    def __init__(self, name: str, file_size: int, files: tuple = ()) -> None:
        self.name = name
        self.file_size = file_size
        self.files = files
class GhostDownloader:
    def __init__(self, exe: str | Path | None = None, *, timeout: float = 120.0) -> None:
        self.exe = Path(exe) if exe else (find_ghd() or Path("ghd.exe"))
        self.timeout = timeout
    def _run(self, args: Sequence[str], *, timeout: float | None = None) -> dict:
        if not self.exe.exists():
            raise GhdNotFound(
                f"找不到 ghd.exe: {self.exe}. 请确认已安装 Ghost Downloader，或设置环境变量 {GHD_ENV} 指向 ghd.exe"
            )
        try:
            completed = subprocess.run(
                [str(self.exe), *args],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise GhdError(f"ghd {args[0] if args else ''} 超时") from exc
        except OSError as exc:
            raise GhdError(f"无法启动下载器 {self.exe.name}：{exc}", stderr=str(exc)) from exc
        raw = (completed.stdout or "").strip()
        if not raw:
            raise GhdError(f"ghd {args[0] if args else ''} 无输出（退出码 {completed.returncode}）",
                           stderr=completed.stderr or "")
        try:
            payload = json.loads(raw.splitlines()[-1])
        except json.JSONDecodeError as exc:
            raise GhdError(f"ghd 返回非 JSON: {raw[:200]}", stderr=completed.stderr or "") from exc
        if payload.get("error"):
            err = payload["error"]
            raise GhdError(err.get("message") or str(err), code=str(err.get("code") or ""),
                           stderr=completed.stderr or "")
        return payload.get("result")
    def probe(self, url: str, headers: dict[str, str] | None = None) -> ProbeResult:
        args = ["probe", url]
        for key, value in (headers or {}).items():
            args += ["-H", f"{key}: {value}"]
        result = self._run(args) or {}
        return ProbeResult(result.get("name") or "", int(result.get("fileSize") or 0),
                           tuple(result.get("files") or ()))
    def tasks(self, status: str | None = None) -> list[Task]:
        args = ["tasks"]
        if status:
            args += ["-s", status]
        return [Task.from_json(item) for item in self._run(args) or []]
    def task(self, task_id: str) -> Task:
        return Task.from_json(self._run(["task", task_id]) or {})
    def _header_args(self, headers: dict[str, str] | None) -> list[str]:
        args: list[str] = []
        for key, value in (headers or {}).items():
            args += ["-H", f"{key}: {value}"]
        return args
    def add(self, url: str, *, folder: str | Path | None = None, name: str | None = None,
            headers: dict[str, str] | None = None, select: Iterable[int] | None = None,
            conflict: str | None = None) -> Task:
        args = ["add", url]
        if folder:
            args += ["-o", str(folder)]
        if name:
            args += ["--name", name]
        args += self._header_args(headers)
        if select:
            args += ["--select", ",".join(str(i) for i in select)]
        if conflict:
            args += ["--conflict", conflict]
        result = self._run(args) or []
        if not isinstance(result, list) or not result:
            raise GhdError("ghd add 没有返回任务")
        entry = result[0]
        if entry.get("error"):
            err = entry["error"]
            raise GhdError(err.get("message") or str(err), code=str(err.get("code") or ""))
        task_id = entry.get("taskId") or ""
        if not task_id:
            raise GhdError("ghd add 未返回 taskId")
        return Task(task_id=task_id, name=entry.get("name") or name or "", status=ST_WAITING)
    def start(self, *task_ids: str) -> list[Task]:
        return [Task.from_json(item) for item in self._run(["start", *task_ids]) or []]
    def pause(self, *task_ids: str) -> list[Task]:
        return [Task.from_json(item) for item in self._run(["pause", *task_ids]) or []]
    def remove(self, *task_ids: str) -> None:
        self._run(["remove", *task_ids])
def download_folder(default: str = "") -> str:
    path = _config_path()
    if not path:
        return default
    general = _read_json(path).get("GeneralDownload") or {}
    return str(general.get("DownloadFolder") or default) if isinstance(general, dict) else default
