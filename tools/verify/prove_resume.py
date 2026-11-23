"""prove-it：证明「中断恢复」测试能抓住重复下载 bug。"""
import re
import subprocess
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TARGET = Path("src/dlhelper/downloader.py")
MARKER = 'if status not in ("done", "submitted"):'


def run() -> tuple[int, int, str]:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_downloader.py", "-q", "-k", "RecoverAfterInterrupt"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out = (r.stdout or "") + (r.stderr or "")
    passed = sum(int(m) for m in re.findall(r"(\d+) passed", out))
    failed = sum(int(m) for m in re.findall(r"(\d+) failed", out))
    return passed, failed, "\n".join(out.strip().splitlines()[-3:])


original = TARGET.read_text(encoding="utf-8")
if MARKER not in original:
    print("找不到注入点")
    raise SystemExit(2)

backup = TARGET.with_suffix(".py.bak")
backup.write_text(original, encoding="utf-8")

try:
    # 注入旧逻辑：只认 done，submitted 一律重下
    injected = original.replace(
        MARKER,
        'if status != "done":',
    )
    assert injected != original
    TARGET.write_text(injected, encoding="utf-8")

    p, f, tail = run()
    print("--- 注入旧逻辑（只认 done）后 ---")
    print(tail)
    print(f"passed={p} failed={f}")
finally:
    TARGET.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
    backup.unlink()

p2, f2, tail2 = run()
print("\n--- 恢复修复后 ---")
print(tail2)
print(f"passed={p2} failed={f2}")

ok = f > 0 and f2 == 0 and p2 > 0
print(f"\n{'✅ 测试能抓住重复下载 bug' if ok else '❌ 测试无效'}")
raise SystemExit(0 if ok else 1)
