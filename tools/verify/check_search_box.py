"""核实搜索框内容：占位符是否被误当成了实际文本。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtWidgets import QApplication, QLineEdit

from dlhelper.models import FileTree, RemoteFile, ShareInfo
from dlhelper.picker import FilePickerDialog

app = QApplication.instance() or QApplication([])
tree = FileTree(
    info=ShareInfo(share_key="k", title="t"),
    files=[RemoteFile(fid=str(i), name=f"f{i}.mkv", size=10) for i in range(3)],
)
dlg = FilePickerDialog(tree)
dlg.show()
app.processEvents()

print("搜索框 text()      :", repr(dlg.search.text()))
print("搜索框 placeholder :", repr(dlg.search.placeholderText()))
print("搜索框是否有焦点   :", dlg.search.hasFocus())
print()
ok = dlg.search.text() == ""
print(f"{'✅ 搜索框为空，之前看到的是占位符样式问题' if ok else '❌ 占位符被写进了实际文本'}")
dlg.close()
raise SystemExit(0 if ok else 1)
