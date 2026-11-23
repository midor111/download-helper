"""核实「只选当前筛选结果」的语义是否与按钮文案一致。

按钮叫「只选当前筛选结果」，用户期望：过滤后点它 -> 只有可见的被选中，
被过滤掉的不再被选中。若隐藏项仍保持勾选，语义就与文案矛盾。
"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtWidgets import QApplication

from dlhelper.models import FileTree, RemoteFile, ShareInfo
from dlhelper.picker import FilePickerDialog

app = QApplication.instance() or QApplication([])

tree = FileTree(
    info=ShareInfo(share_key="k", title="t"),
    files=[
        RemoteFile(fid="a", name="e01.mkv", size=100, path=("剧",)),
        RemoteFile(fid="b", name="e02.mkv", size=100, path=("剧",)),
        RemoteFile(fid="c", name="info.txt", size=10, path=("剧",)),
        RemoteFile(fid="d", name="sub.rar", size=20),
    ],
)

print("场景：先全选 4 项，再过滤成 .mkv，点「只选当前筛选结果」")
dlg = FilePickerDialog(tree)
dlg._set_all(True)
print(f"  全选后已选: {len([1 for r in range(4) if dlg.table.item(r,0).checkState().value == 2])} 项")

idx = dlg.ext_box.findData("mkv")
dlg.ext_box.setCurrentIndex(idx)
visible = [r for r in range(4) if not dlg.table.isRowHidden(r)]
print(f"  过滤 .mkv 后可见行: {visible}")

dlg._set_all(True, filtered_only=True)
dlg._accept()
names = sorted(f.name for f in dlg.selected)
print(f"  点「只选当前筛选结果」并确认后，选中的是: {names}")

expected = ["e01.mkv", "e02.mkv"]
ok = names == expected
print()
print(f"{'✅ 符合按钮文案语义' if ok else '❌ 与按钮文案「只选」矛盾 —— 这是 bug'}")
print(f"   期望: {expected}")
print(f"   实际: {names}")
dlg.close()
raise SystemExit(0 if ok else 1)
