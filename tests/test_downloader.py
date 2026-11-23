"""调度层离线测试：用假对象替掉 ghd 与网络，验证状态机。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dlhelper.downloader import Downloader, Job, Ledger
from dlhelper.ghd import ST_COMPLETED, ST_FAILED, ST_RUNNING, ST_WAITING, Task
from dlhelper.models import RemoteFile
from dlhelper.quark import DirectLink


class FakeGhd:
    """记录调用并按脚本改变任务状态。"""

    def __init__(self, script: list[str] | None = None) -> None:
        self.script = script or []
        self.added: list[dict] = []
        self.removed: list[str] = []
        self.status: dict[str, str] = {}
        self._n = 0

    def add(self, url, *, folder=None, name=None, headers=None, select=None, conflict=None):
        self._n += 1
        task_id = f"tsk_{self._n}"
        self.added.append(
            {"url": url, "folder": folder, "name": name, "headers": headers, "task_id": task_id}
        )
        self.status[task_id] = self.script.pop(0) if self.script else ST_COMPLETED
        return Task(task_id=task_id, name=name or "file.bin", status=ST_WAITING)

    def task(self, task_id):
        status = self.status.get(task_id, ST_COMPLETED)
        return Task(task_id=task_id, name="file.bin", status=status)

    def remove(self, *ids):
        self.removed.extend(ids)


class FakeClient:
    share_key = "share1"

    def __init__(self, url="https://dl-c-x.drive.quark.cn/a?auth_key=1-2-21600-s") -> None:
        self.url = url
        self.calls = 0

    def get_direct_link(self, file):
        self.calls += 1
        return DirectLink(url=self.url, file=file, via="preview", expires_in=21600)

    def download_headers(self, link):
        return {}


def make_file(fid: str = "f1", name: str = "a.bin") -> RemoteFile:
    return RemoteFile(fid=fid, name=name, size=1024)


class TestLedger:
    def test_roundtrip(self, tmp_path: Path) -> None:
        path = tmp_path / "ledger.json"
        ledger = Ledger(path)
        ledger.put("s", "f", {"name": "x", "status": "done"})
        assert path.exists()

        again = Ledger(path)
        assert again.get("s", "f")["name"] == "x"
        assert again.get("s", "f")["status"] == "done"

    def test_key_does_not_collide_with_fid(self, tmp_path: Path) -> None:
        """回归：曾因 fid 关键字与位置参数重名而崩溃。"""
        ledger = Ledger(tmp_path / "l.json")
        ledger.put("s", "f1", {"fid": "f1", "name": "n"})
        assert ledger.get("s", "f1")["fid"] == "f1"

    def test_missing_file_is_empty(self, tmp_path: Path) -> None:
        assert Ledger(tmp_path / "nope.json").entries == {}

    def test_corrupt_file_is_tolerated(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        assert Ledger(path).entries == {}


class TestDownloaderHappyPath:
    def test_single_file_completes(self, tmp_path: Path) -> None:
        ghd = FakeGhd([ST_COMPLETED])
        client = FakeClient()
        dl = Downloader(
            client, ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01,
        )
        jobs = dl.run([make_file()])
        assert [j.status for j in jobs] == ["done"]
        assert len(ghd.added) == 1
        assert ghd.added[0]["url"].startswith("https://dl-c-")

    def test_retries_on_failure_then_succeeds(self, tmp_path: Path) -> None:
        ghd = FakeGhd([ST_FAILED, ST_COMPLETED])
        client = FakeClient()
        dl = Downloader(
            client, ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01, max_retries=2,
        )
        jobs = dl.run([make_file()])
        assert jobs[0].status == "done"
        assert client.calls == 2          # 重新解析了一次直链
        assert len(ghd.removed) == 1      # 失败任务被移除

    def test_gives_up_after_max_retries(self, tmp_path: Path) -> None:
        ghd = FakeGhd([ST_FAILED, ST_FAILED, ST_FAILED, ST_FAILED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01, max_retries=1,
        )
        jobs = dl.run([make_file()])
        assert jobs[0].status == "failed"

    def test_skips_when_already_downloaded(self, tmp_path: Path) -> None:
        existing = tmp_path / "a.bin"
        existing.write_bytes(b"x" * 10)

        ledger = Ledger(tmp_path / "l.json")
        ledger.put("share1", "f1", {"name": "a.bin", "status": "done", "folder": str(tmp_path)})

        ghd = FakeGhd()
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01,
        )
        jobs = dl.run([make_file()])
        assert jobs[0].status == "skipped"
        assert ghd.added == []

    def test_does_not_skip_when_file_missing_on_disk(self, tmp_path: Path) -> None:
        ledger = Ledger(tmp_path / "l.json")
        ledger.put("share1", "f1", {"name": "a.bin", "status": "done", "folder": str(tmp_path)})

        ghd = FakeGhd([ST_COMPLETED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01,
        )
        jobs = dl.run([make_file()])
        assert jobs[0].status == "done"
        assert len(ghd.added) == 1


class TestDownloaderMultiple:
    def test_submits_each_file_once(self, tmp_path: Path) -> None:
        ghd = FakeGhd([ST_COMPLETED, ST_COMPLETED, ST_COMPLETED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01,
        )
        files = [make_file("f1", "a.bin"), make_file("f2", "b.bin"), make_file("f3", "c.bin")]
        jobs = dl.run(files)
        assert len(ghd.added) == 3
        assert all(j.status == "done" for j in jobs)
        assert dl.summary() == {"done": 3}

    def test_summary_counts_failed(self, tmp_path: Path) -> None:
        ghd = FakeGhd([ST_FAILED, ST_FAILED, ST_FAILED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01, max_retries=0,
        )
        dl.run([make_file()])
        assert dl.summary().get("failed") == 1


class TestJobModel:
    def test_finished_states(self) -> None:
        job = Job(file=make_file())
        assert not job.is_finished
        for status in ("done", "failed", "skipped"):
            job.status = status
            assert job.is_finished

    def test_ledger_written_on_submit(self, tmp_path: Path) -> None:
        ghd = FakeGhd([ST_COMPLETED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01,
        )
        dl.run([make_file()])
        raw = json.loads((tmp_path / "l.json").read_text(encoding="utf-8"))
        record = raw["share1:f1"]
        assert record["status"] == "done"
        assert record["via"] == "preview"

class TestStaleLinkRecovery:
    """排队久到直链失效时，应重新解析并重推，而不是死等。"""

    def test_waiting_too_long_triggers_reparse(self, tmp_path: Path) -> None:
        ghd = FakeGhd([ST_WAITING, ST_COMPLETED])
        client = FakeClient()
        dl = Downloader(
            client, ghd=ghd, folder=tmp_path, ledger_path=tmp_path / "l.json",
            poll_interval=0.01, max_retries=2,
        )
        # 直链 TTL 极短、且已过去很久 -> 触发 stale 重推
        original_run = dl.run

        def run_and_age(files):
            jobs = []
            # 先提交一轮，然后人为把时间戳拨老
            for item in files:
                job = Job(file=item)
                jobs.append(job)
            dl.jobs = jobs
            dl._submit(jobs[0])
            jobs[0].submitted_at -= 3600      # 假装排队了一小时
            jobs[0].link_ttl = 60             # 直链只有 60 秒
            dl._refresh()
            return jobs

        jobs = run_and_age([make_file()])
        assert client.calls == 2, "应当重新解析了一次直链"
        assert len(ghd.removed) == 1, "过期任务应被移除"

    def test_stale_after_uses_ttl_fraction(self, tmp_path: Path) -> None:
        dl = Downloader(
            FakeClient(), ghd=FakeGhd(), folder=tmp_path,
            ledger_path=tmp_path / "l.json", poll_interval=0.01,
        )
        job = Job(file=make_file(), link_ttl=21600)      # 6 小时
        assert dl._stale_after(job) == pytest.approx(21600 * 0.7)

        job2 = Job(file=make_file(), link_ttl=30)         # 极短 -> 保底 5 分钟
        assert dl._stale_after(job2) == 300.0

        job3 = Job(file=make_file(), link_ttl=0)          # 未知 -> 按 6 小时估
        assert dl._stale_after(job3) == pytest.approx(6 * 3600 * 0.7)

class TestRecoverAfterInterrupt:
    """回归：程序在下载中途退出后，不应把已下好的文件重新下一遍。

    真实场景：账本停在 submitted，但文件其实已经完整落盘
    （用户退出、关机、崩溃都会这样）。旧逻辑只认 status == "done"，
    于是几个 G 的分卷会被白白重下。
    """

    def _setup(self, tmp_path, status: str, disk_size: int, declared: int):
        from dlhelper.downloader import Ledger

        f = tmp_path / "a.bin"
        f.write_bytes(b"x" * disk_size)
        led = Ledger(tmp_path / "l.json")
        led.put("share1", "f1", {
            "name": "a.bin",
            "status": status,
            "folder": str(tmp_path),
            "size": declared,
        })
        return f

    def test_submitted_with_complete_file_is_skipped(self, tmp_path):
        from dlhelper.downloader import Downloader
        from dlhelper.models import RemoteFile

        self._setup(tmp_path, "submitted", disk_size=100, declared=100)
        ghd = FakeGhd([ST_COMPLETED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path,
            ledger_path=tmp_path / "l.json", poll_interval=0.01,
        )
        jobs = dl.run([RemoteFile(fid="f1", name="a.bin", size=100)])
        assert jobs[0].status == "skipped", "已完整落盘的应跳过"
        assert ghd.added == [], "不应重新提交下载"

    def test_submitted_with_partial_file_is_redownloaded(self, tmp_path):
        """文件大小与声明不符（下到一半）时必须重下。"""
        from dlhelper.downloader import Downloader
        from dlhelper.models import RemoteFile

        self._setup(tmp_path, "submitted", disk_size=40, declared=100)
        ghd = FakeGhd([ST_COMPLETED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path,
            ledger_path=tmp_path / "l.json", poll_interval=0.01,
        )
        jobs = dl.run([RemoteFile(fid="f1", name="a.bin", size=100)])
        assert jobs[0].status == "done"
        assert len(ghd.added) == 1, "残文件应该重新下载"

    def test_submitted_recovery_marks_ledger_done(self, tmp_path):
        """恢复后应把账本补成 done，下次直接命中。"""
        import json

        from dlhelper.downloader import Downloader
        from dlhelper.models import RemoteFile

        self._setup(tmp_path, "submitted", disk_size=100, declared=100)
        dl = Downloader(
            FakeClient(), ghd=FakeGhd([ST_COMPLETED]), folder=tmp_path,
            ledger_path=tmp_path / "l.json", poll_interval=0.01,
        )
        dl.run([RemoteFile(fid="f1", name="a.bin", size=100)])

        raw = json.loads((tmp_path / "l.json").read_text(encoding="utf-8"))
        assert raw["share1:f1"]["status"] == "done"
        assert raw["share1:f1"].get("recovered") is True

    def test_failed_status_is_not_skipped(self, tmp_path):
        """明确失败过的记录不该被当成已完成。"""
        from dlhelper.downloader import Downloader
        from dlhelper.models import RemoteFile

        self._setup(tmp_path, "failed", disk_size=100, declared=100)
        ghd = FakeGhd([ST_COMPLETED])
        dl = Downloader(
            FakeClient(), ghd=ghd, folder=tmp_path,
            ledger_path=tmp_path / "l.json", poll_interval=0.01,
        )
        dl.run([RemoteFile(fid="f1", name="a.bin", size=100)])
        assert len(ghd.added) == 1, "失败的记录应重试"
