"""可靠地注入 bug / 恢复，用来验证测试是否真的能抓住它。"""
import shutil
import subprocess
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TARGET = Path("src/dlhelper/picker.py")
BACKUP = Path("src/dlhelper/picker.py.fixed")

FIXED_MARK = "if filtered_only and row not in visible:"

BUGGY_BODY = """        rows = self._visible_rows() if filtered_only else range(self.table.rowCount())
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.table.blockSignals(True)
        for row in rows:
            cell = self.table.item(row, COL_CHECK)
            if cell:
                cell.setCheckState(state)
        self.table.blockSignals(False)
        self._update_summary()"""


def find_body_span(text: str) -> tuple[int, int]:
    """定位 _set_all 的方法体（从 visible = set(... 到最后一行 _update_summary）。"""
    start = text.index("        visible = set(self._visible_rows())")
    end_marker = "        self._update_summary()"
    end = text.index(end_marker, start) + len(end_marker)
    return start, end


def main() -> int:
    original = TARGET.read_text(encoding="utf-8")
    if FIXED_MARK not in original:
        print("❌ 当前不是修复版，中止")
        return 2

    BACKUP.write_text(original, encoding="utf-8")
    print("已备份修复版 ->", BACKUP)

    start, end = find_body_span(original)
    buggy = original[:start] + BUGGY_BODY + original[end:]
    TARGET.write_text(buggy, encoding="utf-8")
    print("已注入 bug（只选可见行，不动隐藏行）")

    # 确认真的改掉了
    now = TARGET.read_text(encoding="utf-8")
    assert FIXED_MARK not in now, "注入失败：文件里仍有修复代码"
    print("确认注入生效")

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_picker.py", "-q", "-k", "FilteredSelection"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    print("\n--- 注入 bug 后的测试输出 ---")
    print((result.stdout or "").strip()[-1200:])
    print(f"退出码: {result.returncode}")

    # 恢复
    TARGET.write_text(BACKUP.read_text(encoding="utf-8"), encoding="utf-8")
    BACKUP.unlink()
    print("\n已恢复修复版")

    if result.returncode != 0:
        print("\n✅ 测试成功抓住了 bug（注入后失败）")
        return 0
    print("\n❌ 测试没有抓住 bug —— 这测试是无效的")
    return 1


raise SystemExit(main())
