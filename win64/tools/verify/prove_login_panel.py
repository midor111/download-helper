"""prove-it：登录态配置面板的测试真的能抓住 bug。

判据同 prove_ui_fixes.py：以 pytest 输出里的 passed/failed 计数为准，
不看进程退出码（Qt 在 Windows 上退出码不可靠）。

注入的三个 bug 都是真实踩过/会踩的形态：
  A. 菜单里只有一项没有行为 -> 点了没反应（历史上「从图片识别」就是这样）
  B. 验证结果不回到主线程     -> 界面一直「正在验证…」，结果静默丢失
  C. 验证失败却报成功         -> 状态提示撒谎（AGENTS.md 明令禁止）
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

PANEL = Path("win64/dlhelper/ui/login_panel.py")


def run(tests: str) -> tuple[int, int, str]:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "win64/tests/test_login_panel.py", "-q", "-k", tests],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out = (r.stdout or "") + (r.stderr or "")
    passed = sum(int(m) for m in re.findall(r"(\d+) passed", out))
    failed = sum(int(m) for m in re.findall(r"(\d+) failed", out))
    tail = "\n".join(out.strip().splitlines()[-4:])
    return passed, failed, tail


def check(path: Path, start_marker: str, end_marker: str, buggy: str,
          tests: str, label: str) -> bool:
    original = path.read_text(encoding="utf-8")
    if start_marker not in original:
        print(f"❌ {label}: 找不到起始标记 {start_marker!r}")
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

# A: 菜单项存在但没有接行为（文案在、点了没反应）
# attach_to_menu 在 login_panel.py（tray.py 已到 20KB 上限，接线搬不过去）
results.append(
    check(
        PANEL,
        start_marker='    action.triggered.connect(tray.configure_baidu_login)',
        end_marker='    return action',
        buggy="    return action",
        tests="TestMenuEntry",
        label="A. 菜单项没有行为",
    )
)

# B: 验证结果不回主线程（后台线程直接吞掉）
results.append(
    check(
        PANEL,
        start_marker='        """把验证结果交回主线程（后台线程里只发信号，不碰控件）。"""\n        self._verified.emit(verified, detail)',
        end_marker='self._verified.emit(verified, detail)',
        buggy='        """把验证结果交回主线程（后台线程里只发信号，不碰控件）。"""\n        return',
        tests="TestVerificationRunsInBackground",
        label="B. 验证结果不回主线程",
    )
)

# C: 验证失败也报成功（状态撒谎）
results.append(
    check(
        PANEL,
        start_marker='        if verified:',
        end_marker='            self.status_changed.emit("百度登录态已保存")',
        buggy='''        if True:
            self.set_message(f"已保存。{detail} 新开的程序会自动读到，开着的托盘要重启一次。", tone="ok")
            self.status_changed.emit("百度登录态已保存")''',
        tests="TestHonestStatus",
        label="C. 验证失败报成功",
    )
)

# D: 提示被塞回按钮那一行（截图里那句「已保存…」的第二行整段被裁掉）
results.append(
    check(
        PANEL,
        start_marker='        root.addWidget(self.message)\n',
        end_marker='        actions.addStretch(1)',
        buggy='''        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addWidget(self.message, 1)''',
        tests="TestPanelLayoutIsUsable",
        label="D. 提示和按钮同排被裁",
    )
)

print("\n" + "=" * 56)
passed = sum(1 for r in results if r)
print(f"证明结果: {passed}/{len(results)} 个测试能抓住对应 bug")
raise SystemExit(0 if passed == len(results) else 1)
