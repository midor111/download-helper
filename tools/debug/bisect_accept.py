"""定位：_accept 与 save_last_folder 哪一步会挂起。"""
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

from PySide6.QtWidgets import QApplication

from dlhelper.models import FileTree, RemoteFile, ShareInfo
from dlhelper.picker import FilePickerDialog, save_last_folder

app = QApplication.instance() or QApplication([])
tree = FileTree(
    info=ShareInfo(share_key="k", title="t"),
    files=[RemoteFile(fid=str(i), name=f"f{i}.mkv", size=10) for i in range(4)],
)

print("1) _accept with empty selection (should NOT block)", flush=True)
d = FilePickerDialog(tree)
d._accept()
print("   returned, selected =", len(d.selected), flush=True)
d.close()

print("2) save_last_folder", flush=True)
t0 = time.time()
save_last_folder(r"D:\Downloads")
print(f"   done {time.time()-t0:.2f}s", flush=True)

print("3) _accept with selection", flush=True)
d = FilePickerDialog(tree)
d._set_all(True)
d._accept()
print("   selected =", len(d.selected), flush=True)
d.close()

print("ALL OK", flush=True)
