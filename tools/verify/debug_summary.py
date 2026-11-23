import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
from PySide6.QtWidgets import QApplication
from dlhelper.models import FileTree, RemoteFile, ShareInfo
from dlhelper.picker import FilePickerDialog
app = QApplication.instance() or QApplication([])
tree = FileTree(info=ShareInfo(share_key="k", title="t"), files=[
    RemoteFile(fid="a", name="movie.mkv", size=3000, path=("电影",)),
    RemoteFile(fid="b", name="info.nfo", size=10, path=("电影",)),
    RemoteFile(fid="c", name="sub.srt", size=20, path=("字幕",)),
    RemoteFile(fid="d", name="archive.rar", size=5000),
])
d = FilePickerDialog(tree)
print("初始 summary:", repr(d.summary.text()))
print("初始 visible:", d._visible_rows())
print("总文件:", len(d.rows))
d.close()
