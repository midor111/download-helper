"""复现：在后台线程里创建 Qt 对话框会崩溃。

这是当前 tray_main 的真实路径：
share_detected -> runner.submit(work) -> work 里调 _handle_share_interactive
-> _choose_files -> QApplication.instance() + FilePickerDialog.exec()
Qt 要求所有控件在主线程创建，跨线程会直接崩进程（无 Python 异常）。
"""
import os
import sys
import threading
import traceback

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtWidgets import QApplication, QDialog, QLabel

app = QApplication.instance() or QApplication([])

result = {"crashed": False, "error": None}


def build_dialog_in_thread() -> None:
    try:
        dlg = QDialog()
        dlg.setWindowTitle("test")
        QLabel("x", dlg)
        # 不 exec，只构造，看是否安全
        result["built"] = True
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"


t = threading.Thread(target=build_dialog_in_thread)
t.start()
t.join(timeout=10)

print("后台线程构造 QDialog：")
print("  抛出异常:", result["error"])
print("  构造成功:", result.get("built", False))
print()

# 关键：exec() 在后台线程会怎样
print("现在测试 exec() —— 这通常会让进程直接崩溃（无 Python 异常）")
print("（若下方没有输出，说明进程已崩溃）")

def exec_in_thread() -> None:
    try:
        dlg = QDialog()
        dlg.exec()
    except Exception as exc:
        print("  异常:", type(exc).__name__, exc)

t2 = threading.Thread(target=exec_in_thread, daemon=True)
t2.start()
t2.join(timeout=5)
print("exec 测试结束（进程仍存活）")
