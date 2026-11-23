"""精确复现：在后台线程调 QDialog.exec()（进入模态事件循环）。

这等价于当前托盘的真实路径：runner 线程 -> _choose_files -> dialog.exec()。
若进程在此崩溃，说明用户遇到的闪退就是这个。
"""
import sys
import threading

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

print("step1: 主线程建 QApplication", flush=True)
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QVBoxLayout

app = QApplication.instance() or QApplication([])
print("step2: OK", flush=True)

holder = {}


def worker() -> None:
    print("  [后台] 构造对话框", flush=True)
    dlg = QDialog()
    QVBoxLayout(dlg).addWidget(QLabel("在后台线程弹窗"))
    print("  [后台] 即将 exec()（这是危险操作）", flush=True)
    holder["dlg"] = dlg
    # 2 秒后自动关闭，避免永久挂住
    from PySide6.QtCore import QTimer
    QTimer.singleShot(2000, dlg.accept)
    code = dlg.exec()
    print(f"  [后台] exec 返回 {code} —— 居然活着", flush=True)


t = threading.Thread(target=worker, daemon=True)
t.start()
t.join(timeout=10)

print("step3: 主线程继续", flush=True)
alive = t.is_alive()
print(f"  后台线程仍存活: {alive}", flush=True)
print("完成（若上方 step3 未打印，说明已崩溃）", flush=True)
