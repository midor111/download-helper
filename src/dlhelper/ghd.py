"""Ghost Downloader 适配层。

封装 ghd.exe 的 JSON 协议（实测 4.5.11）：
    ghd probe <url> [-H k:v]   -> {result:{name,fileSize,files}}
    ghd add <url> [-o dir] [-H k:v] [--name n] [--select 0,3] [--conflict ...]
                               -> {result:[{url,taskId,name}]}  或 {result:[{url,error}]}
    ghd tasks [-s status]      -> {result:[Task...]}
    ghd task <id>              -> {result:{...Task, files:[]}}
    ghd wait <id>              -> 阻塞直到结束（不用于交互场景）
    ghd start|pause|remove <id>
失败时 stdout 为 {"error":{"code","message"}}，退出码 1；用法错误退出码 2。
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import os
import shutil

# ghd.exe 的定位顺序：
#   1. 环境变量 DLHELPER_GHD（最明确，也便于测试）
#   2. PATH 里的 ghd
#   3. 配置里记住的上次路径
#   4. 常见安装位置（安装版与便携版）
# 硬编码单一路径在别人机器上必然失效，所以做成探测链。
GHD_ENV = "DLHELPER_GHD"

_COMMON_GHD_PATHS = (
    r"C:\Program Files\Ghost Downloader\bin\ghd.exe",
    r"C:\Program Files (x86)\Ghost Downloader\bin\ghd.exe",
    r"D:\Program Files\Ghost Downloader\bin\ghd.exe",
    r"E:\Application\Downloadtools\Ghost Downloader\bin\ghd.exe",
)


def _remembered_ghd() -> str:
    """读取上次成功使用的 ghd 路径。"""
    path = _config_path()
    if not path:
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("ghd_path") or "")
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return ""


def remember_ghd_path(exe: str | Path) -> None:
    """记住可用的 ghd 路径，下次直接命中。"""
    path = _config_path()
    if not path:
        return
    data: dict[str, object] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (json.JSONDecodeError, OSError):
            data = {}
    data["ghd_path"] = str(exe)
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def find_ghd() -> Path | None:
    """按优先级寻找 ghd.exe，找不到返回 None。"""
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

# 任务状态
ST_WAITING = "waiting"
ST_RUNNING = "running"
ST_PAUSED = "paused"
ST_COMPLETED = "completed"
ST_FAILED = "failed"
ACTIVE_STATES = frozenset({ST_WAITING, ST_RUNNING})
TERMINAL_STATES = frozenset({ST_COMPLETED, ST_FAILED})


class GhdError(Exception):
    """ghd 调用失败。"""

    def __init__(self, message: str, code: str = "", stderr: str = "") -> None:
        self.code = code
        self.stderr = stderr
        super().__init__(message)


class GhdNotFound(GhdError):
    """找不到 ghd.exe。"""


@dataclass(slots=True)
class Task:
    """ghd 的一个下载任务。"""

    task_id: str
    name: str
    status: str
    progress: float = 0.0
    file_size: int = 0
    output_folder: str = ""
    error: str | None = None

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

    @property
    def is_done(self) -> bool:
        return self.status == ST_COMPLETED

    @property
    def is_failed(self) -> bool:
        return self.status == ST_FAILED

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATES


@dataclass(slots=True)
class ProbeResult:
    """ghd probe 的结果。"""

    name: str
    file_size: int
    files: tuple[dict, ...] = ()


class GhostDownloader:
    """ghd.exe 的类型化封装。"""

    def __init__(self, exe: str | Path | None = None, *, timeout: float = 120.0) -> None:
        self.exe = Path(exe) if exe else (find_ghd() or Path("ghd.exe"))
        self.timeout = timeout

    # ---------- 底层 ----------

    def _run(self, args: Sequence[str], *, timeout: float | None = None) -> dict:
        if not self.exe.exists():
            raise GhdNotFound(
                f"找不到 ghd.exe: {self.exe}. "
                f"请确认已安装 Ghost Downloader，或设置环境变量 {GHD_ENV} 指向 ghd.exe"
            )

        try:
            completed = subprocess.run(
                [str(self.exe), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise GhdError(f"ghd {args[0] if args else ''} 超时") from exc

        raw = (completed.stdout or "").strip()
        if not raw:
            raise GhdError(
                f"ghd {args[0] if args else ''} 无输出（退出码 {completed.returncode}）",
                stderr=completed.stderr or "",
            )

        try:
            payload = json.loads(raw.splitlines()[-1])
        except json.JSONDecodeError as exc:
            raise GhdError(f"ghd 返回非 JSON: {raw[:200]}", stderr=completed.stderr or "") from exc

        if "error" in payload and payload["error"]:
            err = payload["error"]
            raise GhdError(
                err.get("message") or str(err),
                code=str(err.get("code") or ""),
                stderr=completed.stderr or "",
            )
        return payload.get("result")

    # ---------- 查询 ----------

    def probe(self, url: str, headers: dict[str, str] | None = None) -> ProbeResult:
        """探测 URL 的文件名与大小，不建任务。"""
        args = ["probe", url]
        for key, value in (headers or {}).items():
            args += ["-H", f"{key}: {value}"]
        result = self._run(args) or {}
        return ProbeResult(
            name=result.get("name") or "",
            file_size=int(result.get("fileSize") or 0),
            files=tuple(result.get("files") or ()),
        )

    def tasks(self, status: str | None = None) -> list[Task]:
        """列出任务。"""
        args = ["tasks"]
        if status:
            args += ["-s", status]
        result = self._run(args) or []
        return [Task.from_json(item) for item in result]

    def task(self, task_id: str) -> Task:
        """查单个任务。"""
        result = self._run(["task", task_id]) or {}
        return Task.from_json(result)

    def active_count(self) -> int:
        """正在占用并发槽位的任务数（running + waiting）。"""
        return len(self.tasks(ST_RUNNING)) + len(self.tasks(ST_WAITING))

    def running_count(self) -> int:
        """真正在跑的任务数；可用来推断并发上限是否已满。"""
        return len(self.tasks(ST_RUNNING))

    def find_by_name(self, name: str) -> list[Task]:
        """按文件名找任务，用于去重。"""
        return [t for t in self.tasks() if t.name == name]

    # ---------- 提交 ----------

    def add(
        self,
        url: str,
        *,
        folder: str | Path | None = None,
        name: str | None = None,
        headers: dict[str, str] | None = None,
        select: Iterable[int] | None = None,
        conflict: str | None = None,
    ) -> Task:
        """添加一个下载任务并返回它。"""
        args = ["add", url]
        if folder:
            args += ["-o", str(folder)]
        if name:
            args += ["--name", name]
        for key, value in (headers or {}).items():
            args += ["-H", f"{key}: {value}"]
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
            raise GhdError(
                err.get("message") or str(err), code=str(err.get("code") or "")
            )
        task_id = entry.get("taskId") or ""
        if not task_id:
            raise GhdError("ghd add 未返回 taskId")
        return Task(
            task_id=task_id,
            name=entry.get("name") or name or "",
            status=ST_WAITING,
        )

    # ---------- 控制 ----------

    def start(self, *task_ids: str) -> list[Task]:
        result = self._run(["start", *task_ids]) or []
        return [Task.from_json(item) for item in result]

    def pause(self, *task_ids: str) -> list[Task]:
        result = self._run(["pause", *task_ids]) or []
        return [Task.from_json(item) for item in result]

    def remove(self, *task_ids: str) -> None:
        self._run(["remove", *task_ids])

# ---------- 读取下载器配置 ----------

def _config_path() -> Path | None:
    """定位 Ghost Downloader 的 UserConfig.json。"""
    candidates = []
    local = __import__("os").environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "GhostDownloader" / "UserConfig.json")
    for path in candidates:
        if path.exists():
            return path
    return None


def max_task_num(default: int = 3) -> int:
    """读取下载器的并发任务上限（MaxTaskNum）。

    实测该值来自 %LOCALAPPDATA%%/GhostDownloader/UserConfig.json 的
    GeneralDownload.MaxTaskNum；读不到时退回 3。
    """
    path = _config_path()
    if not path:
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        general = data.get("GeneralDownload") or {}
        value = int(general.get("MaxTaskNum") or default)
        return max(1, value)
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return default


def download_folder(default: str = "") -> str:
    """读取下载器的默认下载目录。"""
    path = _config_path()
    if not path:
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        general = data.get("GeneralDownload") or {}
        return str(general.get("DownloadFolder") or default)
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return default