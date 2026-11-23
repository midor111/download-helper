"""诊断 after() 为什么没执行。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import threading
import time

from PySide6.QtCore import QMetaObject, QObject, Qt, QTimer, Q_ARG, Slot
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])


class Demo(QObject):
    @Slot(object)
    def _run_after(self, func) -> None:
        print("  [主线程] _run_after 被调用")
        func()

    def after_invoke(self, func) -> None:
        try:
            ok = QMetaObject.invokeMethod(
                self, "_run_after", Qt.ConnectionType.QueuedConnection, Q_ARG(object, func)
            )
            print("  invokeMethod 返回:", ok)
        except Exception as exc:
            print("  invokeMethod 异常:", type(exc).__name__, exc)

    def after_timer(self, func) -> None:
        QTimer.singleShot(0, func)


demo = Demo()
executed = []

print("方式1：QMetaObject.invokeMethod + Q_ARG(object, ...)")
demo.after_invoke(lambda: executed.append("invoke"))
for _ in range(20):
    app.processEvents()
    time.sleep(0.01)
print("  执行结果:", executed)

print()
print("方式2：QTimer.singleShot(0, ...) —— 从主线程调用时")
demo.after_timer(lambda: executed.append("timer_main"))
for _ in range(20):
    app.processEvents()
    time.sleep(0.01)
print("  执行结果:", executed)

print()
print("方式3：QTimer.singleShot 从后台线程调用")
def bg():
    demo.after_timer(lambda: executed.append("timer_bg"))
t = threading.Thread(target=bg)
t.start(); t.join()
for _ in range(40):
    app.processEvents()
    time.sleep(0.01)
print("  执行结果:", executed)

print()
print("结论:")
if "invoke" not in executed:
    print("  ❌ invokeMethod + Q_ARG(object) 不生效（Python 对象无法经 Qt 元系统传递）")
if "timer_bg" in executed:
    print("  ✅ QTimer.singleShot 跨线程可用（它是 queued 调用，会回到创建者的线程）")
