"""回归：测试引用的夹具文件必须真的在仓库里。

真实事故（2026-12-10，v0.3.2 发布被拦）：
图片识别测试引用了 win64/tests/assets/qr_quark.png，本地跑 283 passed，
推到 CI 后 4 条全挂——因为 .gitignore 有 `*.png`，夹具根本没进仓库。
本地能过纯粹是因为文件还在本地磁盘上。

这类「本地绿、CI 红」的 bug 最难查，必须在本地就拦住：
扫一遍测试源码里引用的 win64/tests/assets/ 文件，逐个确认存在且被 git 跟踪。
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _referenced_fixtures() -> set[str]:
    """从测试源码里找出引用的 win64/tests/assets/ 下的文件。

    必须锚定 tests 目录下的 assets，不能只匹配 'assets'——
    否则仓库根的 assets/icon.ico（应用图标）会被误认成夹具。
    也跳过本文件：它自己的注释里就写着路径，会被自己的正则匹配到。
    """
    tests_dir = repo_root() / "win64/tests"
    pattern = re.compile(
        r"tests[/\\]assets[/\\]([A-Za-z0-9_\-.]+\.[A-Za-z0-9]+)"
    )
    found: set[str] = set()
    for path in tests_dir.glob("test_*.py"):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in pattern.finditer(text):
            found.add(match.group(1))
    return found


def _tracked_files() -> set[str]:
    """git 里真正跟踪的文件（相对仓库根，正斜杠）。"""
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=repo_root(),
        capture_output=True,
        text=True,
        check=False,
    )
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


class TestFixturesAreCommitted:
    def test_referenced_fixtures_exist_on_disk(self):
        missing = [
            name
            for name in _referenced_fixtures()
            if not (repo_root() / "win64/tests" / "assets" / name).is_file()
        ]
        assert not missing, (
            f"测试引用了不存在的夹具 {missing}。"
            "用 tools/make_qr_fixture.py 之类的方式生成后再跑"
        )

    def test_referenced_fixtures_are_git_tracked(self):
        """存在还不够——必须在 git 里，否则 CI 上就是没有。"""
        tracked = _tracked_files()
        missing = [
            name
            for name in _referenced_fixtures()
            if f"win64/tests/assets/{name}" not in tracked
        ]
        assert not missing, (
            f"这些夹具在本地存在但没进 git：{missing}。\n"
            "CI 上会直接报「文件不存在」，本地却全绿。"
            "常见原因：.gitignore 的 *.png 把它一起忽略了，需要用 "
            "!win64/tests/assets/*.png 放行"
        )
