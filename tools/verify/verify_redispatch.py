
"""端到端：模拟用户实际点两次、并在第一次关掉勾选窗口。"""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlh_e2e_"))
sys.path.insert(0, "src")

from PySide6.QtWidgets import QApplication, QDialog
app = QApplication.instance() or QApplication([])

from dlhelper.tray import TrayApp
from dlhelper.extract import ShareRef

tray = TrayApp(auto_clipboard=False)
calls = []

# 用假的下载阶段，只关心"有没有走到勾选这一步"
def fake_share(ref):
    calls.append(ref)

tray.share_detected.connect(fake_share)

ref = ShareRef(key="9f27c9ff4a06", netdisk="quark")

print("1) 用户第一次解析（手动）")
tray._dispatch(ref, manual=True)
print("   触发次数 =", len(calls))

print("2) 用户把勾选窗口关掉 -> 取消分支执行 forget")
tray.forget(ref)

print("3) 用户再解析同一条链接（手动）")
tray._dispatch(ref, manual=True)
print("   触发次数 =", len(calls), "(期望 2)")

print("4) 自动轮询不应重复触发")
tray._dispatch(ref)          # 自动入口
tray._dispatch(ref)          # 自动入口
print("   触发次数 =", len(calls), "(期望仍为 2)")

ok = len(calls) == 2
print()
print("RESULT:", "PASS" if ok else "FAIL")
tray._on_quit()
sys.exit(0 if ok else 1)
