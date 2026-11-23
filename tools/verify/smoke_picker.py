"""最小化验证：确认 Qt 能构造 FilePickerDialog。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

print("step1: import PySide6")
from PySide6.QtWidgets import QApplication
print("step2: create app")
app = QApplication.instance() or QApplication([])
print("step3: build models")
from dlhelper.models import FileTree, RemoteFile, ShareInfo

tree = FileTree(
    info=ShareInfo(share_key="k", title="测试"),
    files=[
        RemoteFile(fid="a", name="movie.mkv", size=3000, path=("电影",)),
        RemoteFile(fid="b", name="info.nfo", size=10, path=("电影",)),
        RemoteFile(fid="c", name="pack.rar", size=5000),
    ],
)
print("step4: build dialog")
from dlhelper.picker import FilePickerDialog

d = FilePickerDialog(tree)
print("step5: rows =", d.table.rowCount())
print("step6: select all")
d._set_all(True)
d._accept()
print("step7: selected =", [f.name for f in d.selected])
print("step8: summary =", d.picked.text())
d.close()
print("OK")
