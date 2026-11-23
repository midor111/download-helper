"""prove-it：证明这两个修复的测试真能抓住 bug。

A. 后台线程创建 Qt 控件 -> 勾选窗口跨线程，闪退
B. after() 用 Q_ARG(object) -> 回调静默丢失，勾选窗口永远不弹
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


def run(k: str) -> tuple[int, int, str]:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_tray_ui.py", "-q", "-k", k],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out = (r.stdout or "") + (r.stderr or "")
    passed = sum(int(m) for m in re.findall(r"(\d+) passed", out))
    failed = sum(int(m) for m in re.findall(r"(\d+) failed", out))
    return passed, failed, "\n".join(out.strip().splitlines()[-3:])


def prove(path: Path, old: str, new: str, k: str, label: str) -> bool:
    original = path.read_text(encoding="utf-8")
    if old not in original:
        print(f"❌ {label}: 找不到注入点")
        return False
    backup = path.with_suffix(path.suffix + ".bak")
    backup.write_text(original, encoding="utf-8")
    try:
        path.write_text(original.replace(old, new), encoding="utf-8")
        p, f, tail = run(k)
        print(f"\n--- {label}：注入 bug 后 ---")
        print(tail)
        print(f"    passed={p} failed={f}")
    finally:
        path.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
        backup.unlink()

    p2, f2, tail2 = run(k)
    print(f"--- {label}：恢复修复后 ---")
    print(tail2)
    print(f"    passed={p2} failed={f2}")
    ok = f > 0 and f2 == 0 and p2 > 0
    print(f"{'✅' if ok else '❌'} {label}")
    return ok


results = []

# A: 后台解析阶段去创建 Qt 控件
results.append(
    prove(
        Path("tray_main.py"),
        '                from dlhelper.cli import parse_share_only',
        '                from dlhelper.cli import parse_share_only, _choose_files\n                FilePickerDialog = None',
        "TestThreadSafety",
        "A. 后台线程不碰 Qt",
    )
)

# B: after() 用 Q_ARG(object) 的老写法
results.append(
    prove(
        Path("src/dlhelper/tray.py"),
        "        if self._is_main_thread():",
        "        self._pending_calls.clear()\n        return\n        if self._is_main_thread():",
        "test_after_runs_on_main_thread",
        "B. after 回调能到达主线程",
    )
)

print("\n" + "=" * 56)
passed = sum(1 for r in results if r)
print(f"证明结果: {passed}/{len(results)}")
raise SystemExit(0 if passed == len(results) else 1)
