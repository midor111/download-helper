from __future__ import annotations
import json
import time
from pathlib import Path
from dlhelper.infra.config import config_dir
from dlhelper.adapters.download.ghd import (
    ST_COMPLETED, ST_FAILED, ST_WAITING, GhdError, GhostDownloader,
)
from dlhelper.models import RemoteFile
from dlhelper.ports.provider import Provider
class Job:
    __slots__ = ("file", "task_id", "attempts", "status", "error", "submitted_at", "link_ttl")
    def __init__(self, file: RemoteFile, task_id: str = "", attempts: int = 0, status: str = "pending",
                 error: str = "", submitted_at: float = 0.0, link_ttl: int = 0) -> None:
        self.file = file
        self.task_id = task_id
        self.attempts = attempts
        self.status = status
        self.error = error
        self.submitted_at = submitted_at
        self.link_ttl = link_ttl
    @property
    def key(self) -> str:
        return self.file.fid
    @property
    def is_finished(self) -> bool:
        return self.status in ("done", "failed", "skipped")
class Ledger:
    def __init__(self, path: Path, entries: dict[str, dict] | None = None) -> None:
        self.path = path
        self.entries: dict[str, dict] = entries if entries is not None else {}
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
        self.path.write_text(json.dumps(self.entries, ensure_ascii=False, indent=2), encoding="utf-8")
    def get(self, share_key: str, fid: str) -> dict | None:
        return self.entries.get(f"{share_key}:{fid}")
    def put(self, share_key: str, fid: str, fields: dict | None = None, **extra: object) -> None:
        record = self.entries.setdefault(f"{share_key}:{fid}", {})
        if fields:
            record.update(fields)
        if extra:
            record.update(extra)
        record["updated_at"] = int(time.time())
        self.save()
def default_ledger_path() -> Path:
    return config_dir() / "ledger.json"
_INVALID_CHARS = '<>:"/\\|?*'
def _safe_filename(name: str, *, fallback: str = "download.bin") -> str:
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
    def __init__(
        self,
        client: "Provider",
        *,
        ghd: GhostDownloader | None = None,
        folder: str | Path | None = None,
        ledger_path: str | Path | None = None,
        max_retries: int = 2,
        poll_interval: float = 3.0,
        wait_forever: bool = True,
        on_event=None,
    ) -> None:
        self.client = client
        self.ghd = ghd or GhostDownloader()
        self.folder = Path(folder).resolve() if folder else None
        self.max_retries = max_retries
        self.poll_interval = poll_interval
        self.wait_forever = wait_forever
        self.on_event = on_event
        self.ledger = Ledger(Path(ledger_path) if ledger_path else default_ledger_path())
        self.jobs: list[Job] = []
    def _emit(self, event: str, job: Job) -> None:
        if self.on_event:
            try:
                self.on_event(event, job)
            except Exception:
                pass
    def _already_done(self, job: Job) -> bool:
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
        expected = job.file.size or int(record.get("size") or 0)
        if expected and size != expected:
            return False
        if size == 0:
            return False
        self.ledger.put(self.client.share_key, job.key,
                        {"status": "done", "name": name, "recovered": True})
        return True
    def _submit(self, job: Job) -> None:
        job.attempts += 1
        link = self.client.get_direct_link(job.file)
        headers = self.client.download_headers(link)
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
    def _refresh(self) -> None:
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
                self.ledger.put(self.client.share_key, job.key, {"status": "done", "name": task.name})
                self._emit("done", job)
                continue
            if task.status == ST_FAILED:
                self._handle_failure(job, task.error or "下载失败")
                continue
            if task.status == ST_WAITING:
                stuck = now - job.submitted_at
                if job.link_ttl and stuck > self._stale_after(job):
                    self._emit("stale", job)
                    self._handle_failure(job, f"排队 {stuck / 60:.0f} 分钟，直链可能过期", force=True)
    def _stale_after(self, job: Job) -> float:
        ttl = job.link_ttl or 6 * 3600
        return max(ttl * 0.7, 300.0)
    def _handle_failure(self, job: Job, reason: str, *, force: bool = False) -> None:
        job.error = reason
        if not force and job.attempts > self.max_retries:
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
    def run(self, files) -> list[Job]:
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
    def summary(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for job in self.jobs:
            status = job.status if job.status in ("done", "skipped", "failed") else "pending"
            result[status] = result.get(status, 0) + 1
        return result
