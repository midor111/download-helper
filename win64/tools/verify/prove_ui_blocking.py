"""prove-it：证明「UI 不阻塞」的测试真能抓住阻塞 bug。

注入方式：把 TaskRunner.submit 改成同步执行（即在调用线程里直接跑 func），
这等价于回到「托盘在主线程处理下载」的老问题。
"""
import re
import subprocess
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TARGET = Path("win64/dlhelper/infra/task_runner.py")
MARKER = "future = self._pool.submit(wrapper)"


def run() -> tuple[int, int, str]:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "win64/tests/test_task_runner.py", "-q", "-k", "TestTaskRunnerDoesNotBlock"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out = (r.stdout or "") + (r.stderr or "")
    passed = sum(int(m) for m in re.findall(r"(\d+) passed", out))
    failed = sum(int(m) for m in re.findall(r"(\d+) failed", out))
    tail = "\n".join(out.strip().splitlines()[-3:])
    return passed, failed, tail


original = TARGET.read_text(encoding="utf-8")
if MARKER not in original:
    print("找不到注入点")
    raise SystemExit(2)

backup = TARGET.with_suffix(".py.bak")
backup.write_text(original, encoding="utf-8")

try:
    # 注入：同步执行，不提交线程池
    injected = original.replace(
        "            future = self._pool.submit(wrapper)",
        "            wrapper()\n            future = None",
    )
    assert injected != original, "注入失败"
    TARGET.write_text(injected, encoding="utf-8")

    p, f, tail = run()
    print("--- 注入「同步执行」后 ---")
    print(tail)
    print(f"passed={p} failed={f}")
finally:
    TARGET.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
    backup.unlink()

p2, f2, tail2 = run()
print("\n--- 恢复后台执行后 ---")
print(tail2)
print(f"passed={p2} failed={f2}")

ok = f > 0 and f2 == 0 and p2 > 0
print(f"\n{'✅' if ok else '❌'} 测试能抓住 UI 阻塞 bug" if ok else f"\n❌ 测试无效")
raise SystemExit(0 if ok else 1)
