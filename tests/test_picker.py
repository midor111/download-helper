"""勾选界面的离线测试：只验证选择逻辑，不需要真实显示窗口。

用 QT_QPA_PLATFORM=offscreen 让 Qt 在无显示环境下也能构造控件。
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dlhelper.models import FileTree, RemoteFile, ShareInfo  # noqa: E402
from dlhelper.picker import COL_CHECK, FilePickerDialog  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def make_tree() -> FileTree:
    files = [
        RemoteFile(fid="a", name="movie.mkv", size=3000, path=("电影",)),
        RemoteFile(fid="b", name="info.nfo", size=10, path=("电影",)),
        RemoteFile(fid="c", name="sub.srt", size=20, path=("字幕",)),
        RemoteFile(fid="d", name="archive.rar", size=5000, path=()),
    ]
    return FileTree(
        info=ShareInfo(share_key="k", title="测试分享"),
        files=files,
    )


class TestPickerBasics:
    def test_rows_match_files(self, app):
        dialog = FilePickerDialog(make_tree())
        assert dialog.table.rowCount() == 4
        dialog.close()

    def test_nothing_selected_by_default(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._accept()
        assert dialog.selected == []
        dialog.close()

    def test_select_all_then_accept(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        dialog._accept()
        assert len(dialog.selected) == 4
        dialog.close()

    def test_invert_switches_state(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        dialog._invert()
        dialog._accept()
        assert dialog.selected == []
        dialog.close()

    def test_summary_reflects_selection(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        text = dialog.picked.text()
        assert "4 项" in text
        assert "GB" in text or "MB" in text or "KB" in text
        dialog.close()


class TestPickerFilter:
    def test_search_hides_non_matching(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("movie")
        hidden = [r for r in range(4) if dialog.table.isRowHidden(r)]
        assert len(hidden) == 3
        dialog.close()

    def test_search_matches_folder_path(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("字幕")
        visible = [r for r in range(4) if not dialog.table.isRowHidden(r)]
        assert visible == [2]
        dialog.close()

    def test_ext_filter(self, app):
        dialog = FilePickerDialog(make_tree())
        index = dialog.ext_box.findData("mkv")
        assert index > 0
        dialog.ext_box.setCurrentIndex(index)
        visible = [r for r in range(4) if not dialog.table.isRowHidden(r)]
        assert visible == [0]
        dialog.close()

    def test_select_only_filtered(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("movie")
        dialog._set_all(True, filtered_only=True)
        dialog._accept()
        assert [f.fid for f in dialog.selected] == ["a"]
        dialog.close()

    def test_filter_and_search_combine(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("电影")
        index = dialog.ext_box.findData("nfo")
        dialog.ext_box.setCurrentIndex(index)
        visible = [r for r in range(4) if not dialog.table.isRowHidden(r)]
        assert visible == [1]
        dialog.close()


class TestPickerFolder:
    def test_default_folder_shown(self, app):
        dialog = FilePickerDialog(make_tree(), default_folder=r"D:\Downloads")
        assert "Downloads" in dialog.folder_label.text()
        dialog.close()

    def test_start_disabled_without_selection(self, app):
        dialog = FilePickerDialog(make_tree())
        assert not dialog.start_button.isEnabled()
        dialog._set_all(True)
        assert dialog.start_button.isEnabled()
        dialog.close()


class TestExtStats:
    def test_counts_are_sorted(self, app):
        tree = FileTree(
            info=ShareInfo(share_key="k"),
            files=[
                RemoteFile(fid=str(i), name=f"f{i}.mkv", size=1) for i in range(5)
            ]
            + [RemoteFile(fid="z", name="a.rar", size=1)],
        )
        dialog = FilePickerDialog(tree)
        stats = dialog._ext_stats()
        assert stats[0] == ("mkv", 5)
        dialog.close()
