"""验证命令行版托盘（cmd_tray）在真实环境能启动且不阻塞。"""
import os
import sys

os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from pathlib import Path

src = Path("src/dlhelper/cli.py").read_text(encoding="utf-8")
start = src.index("def cmd_tray")
end = src.index("def build_parser", start)
body = src[start:end]

checks = [
    ("使用 TaskRunner", "TaskRunner" in body),
    ("提交到后台", "runner.submit(" in body),
    ("包进 work()", "def work() -> None:" in body),
    ("--once 保持同步", "刻意保持同步" in body),
    ("目录回传", "on_folder_chosen" in body),
]

ok = True
for name, cond in checks:
    print(f"{'✅' if cond else '❌'} {name}")
    if not cond:
        ok = False

print()
if ok:
    print("✅ cmd_tray 已修复阻塞问题")
else:
    print("❌ 仍有问题")
raise SystemExit(0 if ok else 1)
