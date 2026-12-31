"""prove-it：验证新测试真的能抓住修复过的 bug。

判据说明：Qt 在 Windows 上进程退出码可能是 0xC0000005 之类的崩溃码，
即使 pytest 明确报告全部通过。因此这里以 **pytest 输出里的 passed/failed 计数**
为准，而不是进程退出码（这条经验已写入 AGENTS.md）。
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROW = Path("win64/dlhelper/ui/file_row.py")
PICKER = Path("win64/dlhelper/ui/picker.py")


def run(tests: str) -> tuple[int, int, str]:
    """返回 (passed, failed, 末几行输出)。"""
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "win64/tests/test_picker.py", "-q", "-k", tests],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out = (r.stdout or "") + (r.stderr or "")
    passed = sum(int(m) for m in re.findall(r"(\d+) passed", out))
    failed = sum(int(m) for m in re.findall(r"(\d+) failed", out))
    tail = "\n".join(out.strip().splitlines()[-4:])
    return passed, failed, tail


def check(path: Path, start_marker: str, end_marker: str, buggy: str,
          tests: str, label: str, header: str) -> bool:
    original = path.read_text(encoding="utf-8")
    if start_marker not in original:
        print(f"❌ {label}: 找不到起始标记")
        return False

    backup = path.with_suffix(path.suffix + ".bak")
    backup.write_text(original, encoding="utf-8")
    try:
        start = original.index(start_marker)
        end = original.index(end_marker, start) + len(end_marker)
        injected = original[:start] + buggy + original[end:]
        assert injected != original, f"{label}: 替换后内容未变化"
        path.write_text(injected, encoding="utf-8")

        p_bug, f_bug, tail_bug = run(tests)
        print(f"\n--- {label}：注入 bug 后 ---")
        print(tail_bug)
        print(f"    passed={p_bug} failed={f_bug}")
    finally:
        path.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
        backup.unlink()

    p_fix, f_fix, tail_fix = run(tests)
    print(f"--- {label}：恢复修复后 ---")
    print(tail_fix)
    print(f"    passed={p_fix} failed={f_fix}")

    ok = f_bug > 0 and f_fix == 0 and p_fix > 0
    print(f"{'✅' if ok else '❌'} {label} —— {'测试能抓住该 bug' if ok else '测试无效'}")
    return ok


results = []

# A: set_checked 阻断信号 -> 批量操作后统计与按钮状态不更新
results.append(
    check(
        ROW,
        start_marker="    def set_checked(self, value: bool) -> None:",
        end_marker="        self.update()\n",
        buggy='''    def set_checked(self, value: bool) -> None:
        self.checkbox.blockSignals(True)
        self.checkbox.setChecked(value)
        self.checkbox.blockSignals(False)
''',
        tests="TestSelection",
        label="A. set_checked 阻断信号",
        header="",
    )
)

# B: 「只选筛选结果」保留隐藏项
results.append(
    check(
        PICKER,
        start_marker="        visible = set(self._visible_rows())",
        end_marker="        self._update_summary()\n",
        buggy='''        for row in self.rows:
            row.set_checked(checked)
        self._update_summary()
''',
        tests="FilteredSelection",
        label="B. 只选筛选结果保留隐藏项",
        header="",
    )
)

# C: 初始化顺序 -> 初始统计显示「当前显示 0 个」
results.append(
    check(
        PICKER,
        start_marker="        self._build_ui()\n        self._populate()",
        end_marker="        self._update_summary()\n",
        buggy='''        self._update_summary()
        self._build_ui()
        self._populate()
''',
        tests="Filtering",
        label="C. 初始化顺序导致统计错误",
        header="",
    )
)

print("\n" + "=" * 56)
passed = sum(1 for r in results if r)
print(f"证明结果: {passed}/{len(results)} 个测试能抓住对应 bug")
raise SystemExit(0 if passed == len(results) else 1)
