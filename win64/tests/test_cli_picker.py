"""终端勾选方案的离线测试（不依赖 PySide6、不联网）。"""

from __future__ import annotations

import pytest

from dlhelper.cli_picker import _parse_indexes, interactive_pick
from dlhelper.models import FileTree, RemoteFile, ShareInfo


def make_tree(count: int = 5) -> FileTree:
    files = [
        RemoteFile(fid=f"f{i}", name=f"ep{i:02d}.mkv", size=1000 * (i + 1), path=("剧集",))
        for i in range(count)
    ]
    files.append(RemoteFile(fid="nfo", name="info.nfo", size=10, path=("剧集",)))
    files.append(RemoteFile(fid="rar", name="pack.rar", size=99, path=()))
    return FileTree(info=ShareInfo(share_key="k", title="t"), files=files)


def run_script(tree: FileTree, commands: list[str]) -> list[RemoteFile]:
    inputs = iter(commands)
    return interactive_pick(
        tree,
        page_size=3,
        input_func=lambda _prompt="": next(inputs),
        print_func=lambda *a: None,
    )


class TestParseIndexes:
    @pytest.mark.parametrize(
        ("spec", "expected"),
        [
            ("0,3,5-6", {0, 3, 5, 6}),
            ("2-4", {2, 3, 4}),
            ("4-2", {2, 3, 4}),
            ("1，2", {1, 2}),
            ("0", {0}),
            ("", set()),
            ("abc", set()),
            ("100", set()),
            ("-1", set()),
        ],
    )
    def test_specs(self, spec: str, expected: set[int]) -> None:
        assert _parse_indexes(spec, 7) == expected


class TestInteractivePick:
    def test_explicit_indexes(self) -> None:
        tree = make_tree()
        picked = run_script(tree, ["0,2", "done"])
        assert [f.name for f in picked] == ["ep00.mkv", "ep02.mkv"]

    def test_select_all(self) -> None:
        tree = make_tree()
        picked = run_script(tree, ["all", "done"])
        assert len(picked) == len(tree.files)

    def test_none_clears(self) -> None:
        tree = make_tree()
        picked = run_script(tree, ["all", "none", "quit"])
        assert picked == []

    def test_by_extension(self) -> None:
        tree = make_tree()
        picked = run_script(tree, [".mkv", "done"])
        assert all(f.name.endswith(".mkv") for f in picked)
        assert len(picked) == 5

    def test_quit_cancels(self) -> None:
        assert run_script(make_tree(), ["quit"]) == []

    def test_done_without_selection_is_rejected(self) -> None:
        assert run_script(make_tree(), ["done", "quit"]) == []

    def test_eof_cancels(self) -> None:
        tree = make_tree()

        def raise_eof(_prompt: str = "") -> str:
            raise EOFError

        assert interactive_pick(tree, input_func=raise_eof, print_func=lambda *a: None) == []

    def test_unknown_command_is_ignored(self) -> None:
        tree = make_tree()
        picked = run_script(tree, ["??", "1", "done"])
        assert [f.name for f in picked] == ["ep01.mkv"]

    def test_selection_accumulates(self) -> None:
        tree = make_tree()
        picked = run_script(tree, ["0", "1", "2", "done"])
        assert len(picked) == 3

    def test_duplicate_selection_deduped(self) -> None:
        tree = make_tree()
        picked = run_script(tree, ["0", "0", "0", "done"])
        assert len(picked) == 1

    def test_empty_tree(self) -> None:
        tree = FileTree(info=ShareInfo(share_key="k"), files=[])
        assert interactive_pick(tree, input_func=lambda _p="": "done", print_func=lambda *a: None) == []

    def test_paging_does_not_crash(self) -> None:
        tree = make_tree()
        picked = run_script(tree, ["ls", "ls 2", "0", "done"])
        assert len(picked) == 1

    def test_search_then_select(self) -> None:
        """搜索只影响显示，不影响序号选择。"""
        tree = make_tree()
        picked = run_script(tree, ["/.rar", "all", "done"])
        assert len(picked) == len(tree.files)
