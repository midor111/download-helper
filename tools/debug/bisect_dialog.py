"""二分定位：多次构造/关闭 QDialog 是否会挂起。"""
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

print("import", flush=True)
from PySide6.QtWidgets import QApplication

from dlhelper.models import FileTree, RemoteFile, ShareInfo
from dlhelper.picker import FilePickerDialog

print("app", flush=True)
app = QApplication.instance() or QApplication([])

tree = FileTree(
    info=ShareInfo(share_key="k", title="t"),
    files=[RemoteFile(fid=str(i), name=f"f{i}.mkv", size=10) for i in range(4)],
)

for n in range(6):
    t0 = time.time()
    print(f"[{n}] construct...", end=" ", flush=True)
    d = FilePickerDialog(tree)
    print(f"built {time.time()-t0:.2f}s", end=" ", flush=True)
    d.close()
    print(f"closed {time.time()-t0:.2f}s", flush=True)

print("ALL OK", flush=True)
