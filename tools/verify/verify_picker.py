"""逐项验证图形界面交互（不经过 pytest，避免进程退出问题）。"""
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
from dlhelper.picker import COL_CHECK, FilePickerDialog

app = QApplication.instance() or QApplication([])


def tree() -> FileTree:
    return FileTree(
        info=ShareInfo(share_key="k", title="测试分享"),
        files=[
            RemoteFile(fid="a", name="movie.mkv", size=3000, path=("电影",)),
            RemoteFile(fid="b", name="info.nfo", size=10, path=("电影",)),
            RemoteFile(fid="c", name="sub.srt", size=20, path=("字幕",)),
            RemoteFile(fid="d", name="archive.rar", size=5000),
        ],
    )


results = []


def check(name: str, condition: bool, detail: str = "") -> None:
    results.append((name, condition, detail))
    print(f"{'✅' if condition else '❌'} {name}{('  ' + detail) if detail else ''}")


# 1 行数
d = FilePickerDialog(tree())
check("行数=4", d.table.rowCount() == 4, str(d.table.rowCount()))

# 2 默认不选
d._accept()
check("默认未选", d.selected == [], str(len(d.selected)))
d.close()

# 3 全选
d = FilePickerDialog(tree())
d._set_all(True)
d._accept()
check("全选=4", len(d.selected) == 4, str(len(d.selected)))
d.close()

# 4 反选
d = FilePickerDialog(tree())
d._set_all(True)
d._invert()
d._accept()
check("全选后反选=0", d.selected == [])
d.close()

# 5 搜索过滤
d = FilePickerDialog(tree())
d.search.setText("movie")
hidden = sum(1 for r in range(4) if d.table.isRowHidden(r))
check("搜索 movie 隐藏 3 行", hidden == 3, f"hidden={hidden}")
d.close()

# 6 搜索匹配目录
d = FilePickerDialog(tree())
d.search.setText("字幕")
visible = [r for r in range(4) if not d.table.isRowHidden(r)]
check("搜索目录名命中", visible == [2], str(visible))
d.close()

# 7 类型过滤
d = FilePickerDialog(tree())
idx = d.ext_box.findData("mkv")
d.ext_box.setCurrentIndex(idx)
visible = [r for r in range(4) if not d.table.isRowHidden(r)]
check("类型 .mkv 只留 1 行", visible == [0], str(visible))
d.close()

# 8 只选筛选结果
d = FilePickerDialog(tree())
d.search.setText("movie")
d._set_all(True, filtered_only=True)
d._accept()
check("只选筛选结果", [f.fid for f in d.selected] == ["a"], str([f.fid for f in d.selected]))
d.close()

# 9 统计文本
d = FilePickerDialog(tree())
d._set_all(True)
text = d.picked.text()
check("统计含 4 项", "4 项" in text, text)
d.close()

# 10 未选时按钮禁用
d = FilePickerDialog(tree())
disabled_when_empty = not d.start_button.isEnabled()
d._set_all(True)
enabled_after = d.start_button.isEnabled()
check("未选禁用/选中启用", disabled_when_empty and enabled_after)
d.close()

# 11 默认目录显示
d = FilePickerDialog(tree(), default_folder=r"D:\Downloads")
check("显示默认目录", "Downloads" in d.folder_label.text(), d.folder_label.text())
d.close()

# 12 扩展名统计排序
t2 = FileTree(
    info=ShareInfo(share_key="k"),
    files=[RemoteFile(fid=str(i), name=f"f{i}.mkv", size=1) for i in range(5)]
    + [RemoteFile(fid="z", name="a.rar", size=1)],
)
d = FilePickerDialog(t2)
stats = d._ext_stats()
check("扩展名统计排序", stats[0] == ("mkv", 5), str(stats[:2]))
d.close()

# 13 选择列可勾选
d = FilePickerDialog(tree())
item = d.table.item(0, COL_CHECK)
check("选择列存在", item is not None)
d.close()

passed = sum(1 for _n, ok, _d in results if ok)
print(f"\n通过 {passed}/{len(results)}")
raise SystemExit(0 if passed == len(results) else 1)
