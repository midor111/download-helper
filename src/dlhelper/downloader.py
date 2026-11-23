"""下载调度层：把「文件清单」变成「下载完成」。

核心职责（每条都对应实测到的问题）：
1. 去重     —— ghd 不查重，同一 URL 提交两次会得到两个任务（实测）。
                因此用本地账本按 (share_key, fid) 记录，提交前先查。
2. 排队     —— 并发上限固定 3，被占满时新任务只能等（实测 running 恒为 3）。
                直链寿命 6~23 小时，等待是安全的，但要防止无限期挂起。
3. 重试     —— 直链失效、任务失败时重新解析一次直链再推，最多 N 次。
4. 清理     —— 任务到终态后释放跟踪，避免内存与轮询浪费。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

from .ghd import (
    ST_COMPLETED,
    ST_FAILED,
    ST_WAITING,
    GhdError,
    GhostDownloader,
)
from .models import RemoteFile
from .quark import QuarkClient


@dataclass(slots=True)
class Job:
    """一个待下载任务。"""

    file: RemoteFile
    task_id: str = ""
    attempts: int = 0
    status: str = "pending"     # pending / submitted / done / failed / skipped
    error: str = ""
    submitted_at: float = 0.0   # 提交时刻，用于判断排队是否久到直链失效
    link_ttl: int = 0           # 本次直链有效期（秒），0 表示未知

    @property
    def key(self) -> str:
        return self.file.fid

    @property
    def is_finished(self) -> bool:
        return self.status in ("done", "failed", "skipped")


@dataclass
class Ledger:
    """本地账本：记录已提交过的文件，跨进程去重。"""

    path: Path
    entries: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.entries = raw
        except (json.JSONDecodeError, OSError):
            self.entries = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.entries, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def get(self, share_key: str, fid: str) -> dict | None:
        return self.entries.get(f"{share_key}:{fid}")

    def put(self, share_key: str, fid: str, fields: dict | None = None, **extra: object) -> None:
        """写入一条记录。fields 用 dict 传入，避免与 fid/name 等键名冲突。"""
        key = f"{share_key}:{fid}"
        record = self.entries.setdefault(key, {})
        if fields:
            record.update(fields)
        if extra:
            record.update(extra)
        record["updated_at"] = int(time.time())
        self.save()


def default_ledger_path() -> Path:
    """账本的默认位置。

    固定在配置目录下，而不是相对当前工作目录：托盘版从任意目录启动
    （尤其是打包后的 exe），相对路径会把账本写到各处，去重记录随之失效，
    表现为「同一个文件被重复下载」。
    DLHELPER_HOME 覆盖与界面配置保持一致，测试不会污染真实目录。
    """
    import os

    override = os.environ.get("DLHELPER_HOME")
    base = Path(override) if override else Path.home() / ".dlhelper"
    return base / "ledger.json"


_INVALID_CHARS = '<>:"/\\|?*'


def _safe_filename(name: str, *, fallback: str = "download.bin") -> str:
    """把网盘文件名变成 Windows 合法文件名，并保留可读性。"""
    cleaned = "".join("_" if ch in _INVALID_CHARS or ord(ch) < 32 else ch for ch in (name or ""))
    cleaned = cleaned.strip().strip(".")
    if not cleaned:
        return fallback
    stem = cleaned.split(".")[0].upper()
    if stem in {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        cleaned = "_" + cleaned
    return cleaned[:180]


class Downloader:
    """把文件清单推进下载器并跟踪到结束。"""

    def __init__(
        self,
        client: QuarkClient,
        *,
        ghd: GhostDownloader | None = None,
        folder: str | Path | None = None,
        ledger_path: str | Path | None = None,
        max_retries: int = 2,
        poll_interval: float = 3.0,
        wait_forever: bool = True,
        on_event: Callable[[str, Job], None] | None = None,
    ) -> None:
        self.client = client
        self.ghd = ghd or GhostDownloader()
        self.folder = Path(folder).resolve() if folder else None
        self.max_retries = max_retries
        self.poll_interval = poll_interval
        self.wait_forever = wait_forever
        self.on_event = on_event
        ledger_file = Path(ledger_path) if ledger_path else default_ledger_path()
        self.ledger = Ledger(ledger_file)
        self.jobs: list[Job] = []

    # ---------- 事件 ----------

    def _emit(self, event: str, job: Job) -> None:
        if self.on_event:
            try:
                self.on_event(event, job)
            except Exception:
                pass

    # ---------- 提交 ----------

    def _already_done(self, job: Job) -> bool:
        """判断是否应跳过下载。

        两种情形都跳过：
        1. 账本记为 done，且文件仍在磁盘上 —— 正常的下过且没删
        2. 账本停在 submitted（程序中途退出/崩溃），但文件已完整落盘
           —— 否则会把已经下好的几个 G 重新下一遍
        """
        record = self.ledger.get(self.client.share_key, job.key)
        if not record:
            return False

        status = record.get("status")
        if status not in ("done", "submitted"):
            return False

        target = self.folder or Path(record.get("folder") or "")
        name = record.get("name") or job.file.name
        if not (target and name):
            return False

        candidate = target / name
        if not candidate.exists():
            return False
        try:
            size = candidate.stat().st_size
        except OSError:
            return False

        if status == "done":
            return size > 0

        # status == "submitted"：只在大小与声明一致时才算完成，
        # 避免把下载到一半的残文件当成已下好。
        expected = job.file.size or int(record.get("size") or 0)
        if expected and size != expected:
            return False
        if size == 0:
            return False

        # 顺带把账本补成 done，下次直接命中
        self.ledger.put(
            self.client.share_key, job.key,
            {"status": "done", "name": name, "recovered": True},
        )
        return True

    def _submit(self, job: Job) -> None:
        """取直链并提交给下载器。"""
        job.attempts += 1
        link = self.client.get_direct_link(job.file)
        headers = self.client.download_headers(link)

        # 必须显式给文件名：dl-c 直链的 URL 里没有 filename 参数，
        # ghd 会退化成 URL 末段（实测得到 66c6f167....bin），破坏续传与可读性。
        task = self.ghd.add(
            link.url,
            folder=self.folder,
            name=_safe_filename(job.file.name),
            headers=headers or None,
            conflict="overwrite",
        )
        job.task_id = task.task_id
        job.status = "submitted"
        job.error = ""
        job.submitted_at = time.time()
        job.link_ttl = link.expires_in or 0

        self.ledger.put(
            self.client.share_key,
            job.key,
            {
                "name": job.file.name,
                "size": job.file.size,
                "task_id": task.task_id,
                "folder": str(self.folder) if self.folder else "",
                "via": link.via,
                "status": "submitted",
            },
        )
        self._emit("submitted", job)

    # ---------- 轮询 ----------

    def _refresh(self) -> None:
        """刷新所有在跑任务的状态。

        直链会过期，而下载器并发只有 3，排队可能长达数小时（实测 GTA 分卷
        每 4 分钟只推进 0.3%）。因此这里要处理「排队超时」：
        直链可能在任务真正开始前就失效，此时移除残任务并重新解析重推。
        """
        now = time.time()
        for job in self.jobs:
            if job.status != "submitted" or not job.task_id:
                continue
            try:
                task = self.ghd.task(job.task_id)
            except GhdError as exc:
                job.error = str(exc)
                continue

            if task.status == ST_COMPLETED:
                job.status = "done"
                self.ledger.put(
                    self.client.share_key, job.key, {"status": "done", "name": task.name}
                )
                self._emit("done", job)
                continue

            if task.status == ST_FAILED:
                self._handle_failure(job, task.error or "下载失败")
                continue

            # 仍在排队：直链可能已过期，超时后换新直链重推
            if task.status == ST_WAITING:
                stuck = now - job.submitted_at
                if job.link_ttl and stuck > self._stale_after(job):
                    self._emit("stale", job)
                    self._handle_failure(job, f"排队 {stuck / 60:.0f} 分钟，直链可能过期", force=True)

    def _stale_after(self, job: Job) -> float:
        """直链剩余寿命的安全阈值：用 ttl 的 70%，且至少 5 分钟。"""
        ttl = job.link_ttl or 6 * 3600
        return max(ttl * 0.7, 300.0)

    def _handle_failure(self, job: Job, reason: str, *, force: bool = False) -> None:
        """失败或过期：在重试额度内重新解析直链并重推。"""
        job.error = reason
        can_retry = force or job.attempts <= self.max_retries
        if job.attempts > self.max_retries and not force:
            job.status = "failed"
            self._emit("failed", job)
            return
        if not can_retry:
            job.status = "failed"
            self._emit("failed", job)
            return

        self._emit("retry", job)
        try:
            if job.task_id:
                self.ghd.remove(job.task_id)
        except GhdError:
            pass
        job.task_id = ""
        job.status = "pending"
        try:
            self._submit(job)
        except Exception as exc:  # noqa: BLE001
            job.status = "failed"
            job.error = str(exc)
            self._emit("failed", job)

    # ---------- 主流程 ----------

    def run(self, files: Sequence[RemoteFile] | Iterable[RemoteFile]) -> list[Job]:
        """提交并跟踪一批文件。"""
        wanted = list(files)
        self.jobs = []

        for item in wanted:
            job = Job(file=item)
            if self._already_done(job):
                job.status = "skipped"
                self.jobs.append(job)
                self._emit("skipped", job)
            else:
                self.jobs.append(job)

        deadline = None if self.wait_forever else time.time() + 24 * 3600

        while True:
            pending = [j for j in self.jobs if j.status == "pending"]
            for job in pending:
                try:
                    self._submit(job)
                except Exception as exc:  # noqa: BLE001
                    job.error = str(exc)
                    job.status = "failed"
                    self._emit("failed", job)

            self._refresh()

            if all(j.is_finished for j in self.jobs):
                break
            if deadline and time.time() > deadline:
                break
            time.sleep(self.poll_interval)

        return self.jobs

    # ---------- 统计 ----------

    def summary(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for job in self.jobs:
            status = "done" if job.status == "done" else (
                "skipped" if job.status == "skipped" else (
                    "failed" if job.status == "failed" else "pending"
                )
            )
            result[status] = result.get(status, 0) + 1
        return result