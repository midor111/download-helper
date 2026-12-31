"""勾选界面的离线测试：只验证用户能感知的行为，不绑定内部实现细节。

用 QT_QPA_PLATFORM=offscreen 在无显示环境下构造控件。
断言尽量走「用户视角」：勾了什么、底部统计说什么、点开始会下载哪些。
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dlhelper.models import FileTree, RemoteFile, ShareInfo  # noqa: E402
from dlhelper.picker import FilePickerDialog  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def make_tree() -> FileTree:
    return FileTree(
        info=ShareInfo(share_key="k", title="测试分享"),
        files=[
            RemoteFile(fid="a", name="movie.mkv", size=3000, path=("电影",)),
            RemoteFile(fid="b", name="info.nfo", size=10, path=("电影",)),
            RemoteFile(fid="c", name="sub.srt", size=20, path=("字幕",)),
            RemoteFile(fid="d", name="archive.rar", size=5000, path=()),
        ],
    )


def visible_indexes(dialog: FilePickerDialog) -> list[int]:
    return dialog._visible_rows()


def checked_fids(dialog: FilePickerDialog) -> list[str]:
    dialog._accept()
    return [f.fid for f in dialog.selected]


class TestRows:
    def test_one_row_per_file(self, app):
        dialog = FilePickerDialog(make_tree())
        assert len(dialog.rows) == 4
        assert dialog.list.count() == 4
        dialog.close()

    def test_row_shows_name_and_size(self, app):
        dialog = FilePickerDialog(make_tree())
        row = dialog.rows[0]
        assert row.item.name in row.name_label.text()
        assert "KB" in row.meta_label.text() or "B" in row.meta_label.text()
        dialog.close()

    def test_nothing_checked_by_default(self, app):
        dialog = FilePickerDialog(make_tree())
        assert checked_fids(dialog) == []
        dialog.close()


class TestSelection:
    def test_select_all(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        assert len(checked_fids(dialog)) == 4
        dialog.close()

    def test_select_none(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        dialog._set_all(False)
        assert checked_fids(dialog) == []
        dialog.close()

    def test_invert(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        dialog._invert()
        assert checked_fids(dialog) == []
        dialog.close()

    def test_single_row_toggle(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.rows[2].set_checked(True)
        assert checked_fids(dialog) == ["c"]
        dialog.close()

    def test_summary_counts_selection(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        text = dialog.picked.text()
        assert "4 项" in text
        dialog.close()

    def test_start_disabled_until_selected(self, app):
        dialog = FilePickerDialog(make_tree())
        assert not dialog.start_button.isEnabled()
        dialog.rows[0].set_checked(True)
        assert dialog.start_button.isEnabled()
        dialog.close()


class TestFiltering:
    def test_search_by_name(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("movie")
        assert visible_indexes(dialog) == [0]
        dialog.close()

    def test_search_by_folder(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("字幕")
        assert visible_indexes(dialog) == [2]
        dialog.close()

    def test_filter_by_extension(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.ext_box.setCurrentIndex(dialog.ext_box.findData("mkv"))
        assert visible_indexes(dialog) == [0]
        dialog.close()

    def test_search_and_extension_combine(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("电影")
        dialog.ext_box.setCurrentIndex(dialog.ext_box.findData("nfo"))
        assert visible_indexes(dialog) == [1]
        dialog.close()

    def test_summary_mentions_visible_count_when_filtering(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("movie")
        assert "当前显示 1 个" in dialog.summary.text()
        dialog.close()

    def test_summary_has_no_filter_hint_when_unfiltered(self, app):
        """初始状态不该出现「当前显示 N 个」这类只在筛选时才有意义的提示。"""
        dialog = FilePickerDialog(make_tree())
        assert "当前显示" not in dialog.summary.text()
        dialog.close()

    def test_clearing_search_restores_all(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog.search.setText("movie")
        dialog.search.setText("")
        assert len(visible_indexes(dialog)) == 4
        dialog.close()


class TestFilteredSelectionSemantics:
    """回归：按钮文案是「只选筛选结果」，隐藏项必须被取消。

    曾经的 bug：只做了「选中可见行」，被过滤掉的文件仍保持勾选，
    用户以为只下筛选出的文件，实际连带下了隐藏的。
    """

    def test_only_filtered_unchecks_hidden_rows(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        dialog.ext_box.setCurrentIndex(dialog.ext_box.findData("mkv"))
        dialog._set_all(True, filtered_only=True)
        assert checked_fids(dialog) == ["a"]
        dialog.close()

    def test_hidden_rows_are_really_unchecked(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        dialog.ext_box.setCurrentIndex(dialog.ext_box.findData("mkv"))
        dialog._set_all(True, filtered_only=True)
        for i, row in enumerate(dialog.rows):
            if i not in visible_indexes(dialog):
                assert not row.checked, f"第 {i} 行被隐藏但仍勾选"
        dialog.close()

    def test_summary_matches_would_be_downloaded(self, app):
        dialog = FilePickerDialog(make_tree())
        dialog._set_all(True)
        dialog.ext_box.setCurrentIndex(dialog.ext_box.findData("mkv"))
        dialog._set_all(True, filtered_only=True)
        assert "1 项" in dialog.picked.text()
        dialog.close()


class TestNoSelectionFeedback:
    def test_accept_without_selection_does_not_close(self, app):
        """未选择时点开始：应停留并提示，而不是关窗或卡死。"""
        dialog = FilePickerDialog(make_tree())
        dialog.show()
        dialog._accept()
        assert dialog.selected == []
        assert "还没有选择" in dialog.picked.text()
        dialog.close()

    def test_no_modal_dialog_is_used(self, app):
        """历史教训：模态弹窗会阻塞进程。这里确认提示走的是标签而非弹窗。"""
        import dlhelper.picker as mod

        source = open(mod.__file__, encoding="utf-8").read()
        assert "QMessageBox.information" not in source
        assert "QMessageBox.warning" not in source
        assert "QMessageBox.critical" not in source


class TestFolder:
    def test_default_folder_displayed(self, app):
        dialog = FilePickerDialog(make_tree(), default_folder=r"D:\Downloads")
        assert "Downloads" in dialog.folder_label.text()
        dialog.close()

    def test_empty_folder_uses_placeholder_text(self, app):
        dialog = FilePickerDialog(make_tree())
        assert "默认" in dialog.folder_label.text()
        dialog.close()


class TestExtensionStats:
    def test_sorted_by_count(self, app):
        tree = FileTree(
            info=ShareInfo(share_key="k"),
            files=[RemoteFile(fid=str(i), name=f"f{i}.mkv", size=1) for i in range(5)]
            + [RemoteFile(fid="z", name="a.rar", size=1)],
        )
        dialog = FilePickerDialog(tree)
        stats = dialog._ext_stats()
        assert stats[0] == ("mkv", 5)
        dialog.close()
