"""在真实 Windows 平台下复现：后台线程弹 Qt 对话框。

不使用 offscreen，尽量贴近用户实际环境。
若进程崩溃，下方不会有任何输出（Qt 跨线程崩溃通常不抛异常）。
"""
import sys
import threading
import time

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

print("step1: 创建 QApplication（主线程）", flush=True)
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QVBoxLayout

app = QApplication.instance() or QApplication([])
print("step2: 主线程正常", flush=True)

state = {"error": None, "done": False}


def worker() -> None:
    try:
        print("  [后台线程] 开始构造对话框", flush=True)
        dlg = QDialog()
        layout = QVBoxLayout(dlg)
        layout.addWidget(QLabel("test"))
        print("  [后台线程] 构造完成，准备 exec()", flush=True)
        dlg.setAttribute(0x00000001)  # WA_DeleteOnClose 无关，只为贴近真实
        dlg.show()
        app.processEvents()
        print("  [后台线程] show + processEvents 完成", flush=True)
        state["done"] = True
    except Exception as exc:
        state["error"] = f"{type(exc).__name__}: {exc}"


t = threading.Thread(target=worker)
t.start()
t.join(timeout=8)

print(f"step3: 后台线程结束 done={state['done']} error={state['error']}", flush=True)
print("进程仍存活 —— 说明本机 Qt 对跨线程构造有容错", flush=True)
print("但 exec()（模态事件循环）在后台线程仍然是不安全的", flush=True)
