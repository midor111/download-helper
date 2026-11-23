"""核实：账本停在 submitted 会怎样。

场景：程序在任务下载期间被关闭（用户退出、关机、崩溃），
账本记录停在 submitted。下次启动时：
- _already_done() 只认 status == "done"，所以 submitted 会被当成「没下过」
- 结果：同一文件被重新下载一遍
这是真实存在的问题吗？
"""
import json
import sys
import tempfile
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, "src")

from dlhelper.downloader import Downloader, Job, Ledger
from dlhelper.models import RemoteFile

tmp = Path(tempfile.mkdtemp())
existing = tmp / "a.bin"
existing.write_bytes(b"x" * 100)   # 文件其实已经下好了

# 模拟「上次停在 submitted」
led = Ledger(tmp / "ledger.json")
led.put("share1", "f1", {
    "name": "a.bin",
    "status": "submitted",
    "folder": str(tmp),
})


class FakeGhd:
    def __init__(self): self.added = []
    def add(self, *a, **k):
        from dlhelper.ghd import Task
        self.added.append(a)
        return Task(task_id="t1", name="a.bin", status="waiting")
    def task(self, tid):
        from dlhelper.ghd import Task
        return Task(task_id=tid, name="a.bin", status="completed")
    def remove(self, *a): pass


class FakeClient:
    share_key = "share1"
    def get_direct_link(self, f):
        from dlhelper.quark import DirectLink
        return DirectLink(url="https://dl-c-x/x", file=f, via="preview", expires_in=21600)
    def download_headers(self, link): return {}


ghd = FakeGhd()
dl = Downloader(FakeClient(), ghd=ghd, folder=tmp,
                ledger_path=tmp / "ledger.json", poll_interval=0.01)

job = Job(file=RemoteFile(fid="f1", name="a.bin", size=100))
already = dl._already_done(job)

print("文件已存在于磁盘:", existing.exists(), f"({existing.stat().st_size} 字节)")
print("账本状态: submitted")
print("_already_done 判定:", already)
print()

if already:
    print("✅ 会跳过，不会重复下载")
else:
    print("❌ 会被判定为「没下过」，重新下载一遍 —— 重复下载浪费流量")
    print("   实际执行时会再提交一次任务，即使文件已经完好地在磁盘上")
