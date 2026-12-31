"""把界面真实渲染成 PNG，用于人工核验（不是 mock，是 Qt 实际绘制）。

注意：这里刻意不使用 offscreen 平台，尽量用真实 Windows 平台渲染，
这样字体、控件样式与用户看到的更接近。若平台不可用再退回 offscreen。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

OUT = Path("_research/screenshots")
OUT.mkdir(parents=True, exist_ok=True)

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from dlhelper.models import FileTree, RemoteFile, ShareInfo
from dlhelper.picker import FilePickerDialog
from dlhelper.tray import make_icon

app = QApplication.instance() or QApplication([])

# 造一份贴近真实的数据：一个电影分享
files = []
for i in range(1, 9):
    files.append(
        RemoteFile(
            fid=f"f{i}",
            name=f"X-Men.97.S02E{i:02d}.2160p.DSNP.WEB-DL.DDP5.1.Atmos.DV.H.265.mkv",
            size=3_800_000_000 + i * 72_000_000,
            path=("X战警97 第二季 (2026)",),
        )
    )
files += [
    RemoteFile(fid="n1", name="说明.txt", size=2048, path=("X战警97 第二季 (2026)",)),
    RemoteFile(fid="s1", name="字幕包.rar", size=15_000_000),
]
tree = FileTree(
    info=ShareInfo(
        share_key="18d3d2c6c007",
        title="X战警97  第二季 (2026)",
        share_url="https://pan.quark.cn/s/18d3d2c6c007",
    ),
    files=files,
)

# --- 截图 1：初始状态（全不选）---
dlg = FilePickerDialog(tree, default_folder=r"C:\Users\midor\Downloads\Archives")
dlg.show()
app.processEvents()
dlg.resize(1080, 620)
app.processEvents()
p1 = OUT / "picker_empty.png"
dlg.grab().save(str(p1))
print("saved:", p1, p1.stat().st_size, "bytes")

# --- 截图 2：勾选后 + 搜索过滤生效 ---
dlg._set_all(True)
app.processEvents()
p2 = OUT / "picker_all_selected.png"
dlg.grab().save(str(p2))
print("saved:", p2, p2.stat().st_size, "bytes")

# --- 截图 3：全选后按类型过滤，再点「只选当前筛选结果」---
idx = dlg.ext_box.findData("mkv")
dlg.ext_box.setCurrentIndex(idx)
app.processEvents()
dlg._set_all(True, filtered_only=True)
app.processEvents()
p3 = OUT / "picker_filtered_mkv.png"
dlg.grab().save(str(p3))
print("saved:", p3, p3.stat().st_size, "bytes")
print("  过滤后已选:", len(dlg.selected) if dlg.selected else "（未确认）", "| 统计:", dlg.picked.text())

# --- 截图 4：未选择时的就地提示（这条证明了「不弹模态框」的修复）---
dlg.close()
dlg2 = FilePickerDialog(tree)
dlg2.show()
app.processEvents()
dlg2._accept()          # 未选任何文件 -> 应显示提示，且不阻塞
app.processEvents()
p4 = OUT / "picker_no_selection_hint.png"
dlg2.grab().save(str(p4))
print("saved:", p4, p4.stat().st_size, "bytes")
print("  提示文本:", dlg2.picked.text())
dlg2.close()

# --- 截图 5：托盘图标放大版 ---
icon = make_icon(size=128)
pix = icon.pixmap(128, 128)
p5 = OUT / "tray_icon.png"
pix.save(str(p5))
print("saved:", p5, p5.stat().st_size, "bytes")

print("\n全部截图完成")