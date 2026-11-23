"""冒烟测试 ghd 适配层：只读操作，不提交任何新任务。"""
from __future__ import annotations

import sys

from dlhelper.ghd import GhostDownloader, ST_COMPLETED, ST_RUNNING, ST_WAITING

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ghd = GhostDownloader()
print("exe exists:", ghd.exe.exists())

all_tasks = ghd.tasks()
print(f"任务总数: {len(all_tasks)}")
by_status: dict[str, int] = {}
for t in all_tasks:
    by_status[t.status] = by_status.get(t.status, 0) + 1
print("状态分布:", by_status)

print(f"running={ghd.running_count()}  active={ghd.active_count()}")

first = all_tasks[0]
print(f"\n第一条: {first.name}")
print(f"  id={first.task_id} status={first.status} size={first.file_size} done={first.is_done} active={first.is_active}")

one = ghd.task(first.task_id)
print(f"单查同上: {one.task_id} {one.status}")

done = ghd.tasks(ST_COMPLETED)
print(f"\ncompleted 任务: {len(done)} 条, 示例: {done[0].name if done else '-'}")

# find_by_name 去重能力
hits = ghd.find_by_name("夸克网盘使用指南.pdf")
print(f"\n按名查找 '夸克网盘使用指南.pdf': {len(hits)} 条")
for h in hits:
    print(f"  {h.task_id} status={h.status}")
