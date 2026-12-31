"""回归：应用图标必须真的接上，不能又退回代码绘制的兜底图形。

背景：原来 `make_icon()` 用 QPainter 现画一个圆角方块 + 箭头，
在 16px 下糊成一团。现在改用 assets/icon.ico（含 16~256 各档）。
这条测试锁两件事：
  1. 资源文件真实存在且 ico 内含多档尺寸
  2. 托盘与主窗口都用 app_icon()，不是 make_icon()
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile  # noqa: E402

os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))


def repo_root() -> Path:
    """仓库根目录。

    不用相对路径：CI 或从别处调 pytest 时工作目录未必是仓库根，
    相对路径会 FileNotFoundError（实测在 GitHub Actions 上就这样失败过）。
    """
    return Path(__file__).resolve().parents[2]


class TestIconAssets:
    def test_icon_files_exist(self):
        for name in ("icon.ico", "icon.png"):
            p = repo_root() / "win64" / "assets" / name
            assert p.is_file(), f"缺少图标资源 {p}"
            assert p.stat().st_size > 0

    def test_ico_contains_multiple_sizes(self):
        """Windows 会按场景挑档位，ico 必须是多尺寸而不是单张放大。"""
        from PIL import Image

        with Image.open(repo_root() / "win64" / "assets" / "icon.ico") as im:
            sizes = im.info.get("sizes") or {im.size}
        assert len(sizes) >= 4, f"ico 尺寸档位过少: {sizes}"
        assert (16, 16) in sizes, "16px 是托盘最小档，必须有"
        assert max(w for w, _ in sizes) >= 256, "需要 256px 供高分屏"

    def test_app_icon_loads_real_asset(self):
        pytest.importorskip("PySide6")
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])

        from dlhelper.tray import _asset_dir, app_icon

        assert _asset_dir() is not None, "找不到 assets/ 目录"
        icon = app_icon()
        assert not icon.isNull()
        sizes = [s.width() for s in icon.availableSizes()]
        assert len(sizes) >= 4, f"加载后尺寸档位过少: {sizes}"
        assert min(sizes) <= 16

    def test_assets_are_wired_not_fallback(self):
        """托盘与主窗口都必须用 app_icon()。"""
        tray_src = (repo_root() / "win64/dlhelper/ui/tray.py").read_text(encoding="utf-8")
        assert "self.icon = app_icon()" in tray_src, "托盘要用真实图标"

        win_src = (repo_root() / "win64/dlhelper/ui/main_window.py").read_text(encoding="utf-8")
        assert "setWindowIcon(app_icon())" in win_src, "主窗口要设置图标"

    def test_spec_bundles_icon(self):
        """打包时必须带图标与 assets 数据，否则 exe 里没有。"""
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        assert spec.count('icon=str(ROOT / "assets" / "icon.ico")') == 2, (
            "两个 exe 目标都要设 icon"
        )
        # 必须真的 append 进 datas，注释里出现 "assets" 不算数
        appended = [
            line for line in spec.splitlines()
            if line.strip().startswith("datas.append(") and '"assets"' in line
        ]
        assert len(appended) >= 2, (
            f"图标数据没有 append 进 datas，运行时取不到（只找到 {appended}）"
        )

    def test_fallback_icon_still_works(self):
        """资源缺失时不能崩，要退回代码绘制。"""
        pytest.importorskip("PySide6")
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])

        from dlhelper.tray import make_icon

        icon = make_icon()
        assert not icon.isNull()