"""验证：ghd add 对重复 URL / 已存在文件的行为，以及 --conflict 语义。

只用一个 1MB 的公开直链，下载到临时目录，测完清理。
"""
from __future__ import annotations

import sys, time
from pathlib import Path

from dlhelper.ghd import GhostDownloader
from dlhelper.quark import QuarkClient

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

OUT = Path("_research/dl_test/m2")
OUT.mkdir(parents=True, exist_ok=True)

with QuarkClient("https://pan.quark.cn/s/e7e9d4847ff7") as c:
    tree = c.list_files()
    f = tree.files[0]
    link = c.get_direct_link(f)
    print(f"文件: {f.name} {f.size_text} via={link.via} public={link.is_public}")

ghd = GhostDownloader()
print(f"提交前 running={ghd.running_count()} active={ghd.active_count()}")

# 同一 URL 提交两次，看是否会产生重复任务
t1 = ghd.add(link.url, folder=str(OUT.resolve()), name="dup_test_a.pdf", conflict="overwrite")
print(f"第一次 add -> {t1.task_id} {t1.name}")
time.sleep(1)
t2 = ghd.add(link.url, folder=str(OUT.resolve()), name="dup_test_a.pdf", conflict="overwrite")
print(f"第二次 add -> {t2.task_id} {t2.name}")
print(f"同一 taskId? {t1.task_id == t2.task_id}")

time.sleep(2)
for tid in {t1.task_id, t2.task_id}:
    try:
        task = ghd.task(tid)
        print(f"  {tid}: status={task.status} progress={task.progress} size={task.file_size} out={task.output_folder}")
    except Exception as e:
        print(f"  {tid}: 查询失败 {e}")

# 清理本次测试任务
try:
    ghd.remove(t1.task_id)
    print("已移除测试任务")
except Exception as e:
    print("移除失败:", e)
