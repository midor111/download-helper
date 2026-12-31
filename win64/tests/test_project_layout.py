"""项目布局守卫：两端目录分离、共享解析层只保留一份、构建正确挂载 shared。

对应 2026-12-19 的目录梳理任务：
  - 顶层代码分区：android/（Kotlin 工程 + Python 桥入口）、win64/（桌面端与打包/测试/文档/资源）、shared/（两端共用的解析层）
  - 运行时 dlhelper 是合并包：shared/dlhelper/__init__.py 扩展 __path__ 合并 win64/dlhelper 与 android/python/dlhelper
  - 旧顶层模块名保留为 sys.modules 别名，指向真实分层实现（不再是拷贝/重复逻辑）
  - PyInstaller spec 的 pathex 覆盖 shared；Android Gradle 的 Chaquopy srcDirs 同时挂载 shared 与 android/python
"""

from __future__ import annotations

import importlib
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class TestTopLevelLayout:
    def test_three_code_roots_exist(self):
        assert (REPO / "shared" / "dlhelper" / "__init__.py").is_file()
        assert (REPO / "win64" / "dlhelper").is_dir()
        assert (REPO / "android" / "app" / "src" / "main").is_dir()
        assert (REPO / "android" / "python" / "dlhelper" / "mobile.py").is_file()

    def test_legacy_src_python_root_is_gone(self):
        assert not (REPO / "src" / "dlhelper").exists(), "旧 src/dlhelper 应已迁出，不再保留第二份实现"

    def test_shared_parser_layer_has_single_copy(self):
        for rel in (
            "shared/dlhelper/core/models.py",
            "shared/dlhelper/core/errors.py",
            "shared/dlhelper/quark.py",
            "shared/dlhelper/baidu.py",
            "shared/dlhelper/extract.py",
            "shared/dlhelper/adapters/netdisk/registry.py",
            "shared/dlhelper/ports/provider.py",
            "shared/dlhelper/app/parse.py",
            "win64/dlhelper/app/download.py",
        ):
            assert (REPO / rel).is_file(), f"共享实现缺失：{rel}"
        for rel in (
            "win64/dlhelper/core/models.py",
            "android/python/dlhelper/quark.py",
        ):
            assert not (REPO / rel).exists(), f"不应在平台目录复制共享实现：{rel}"
        # Windows 顶层旧名文件只允许是别名（不含实现类/函数定义）
        for rel in ("win64/dlhelper/quark.py", "win64/dlhelper/baidu.py", "win64/dlhelper/models.py"):
            alias = _read(REPO / rel)
            assert "_sys.modules[__name__] = _real" in alias and "class " not in alias
            assert "def " not in alias

    def test_windows_and_android_have_no_duplicated_kotlin_or_desktop_ui(self):
        assert not (REPO / "android" / "dlhelper").exists()
        assert not (REPO / "win64" / "app" / "src" / "main" / "java").exists()
        assert (REPO / "android" / "app" / "src" / "main" / "java" / "io" / "github" / "downloadhelper" / "mobile" / "MainActivity.kt").is_file()


class TestMergedPackageNamespace:
    def test_dlhelper_path_includes_shared_win64_and_android(self):
        import dlhelper

        paths = [Path(p).resolve() for p in dlhelper.__path__]
        assert (REPO / "shared" / "dlhelper").resolve() in paths
        assert (REPO / "win64" / "dlhelper").resolve() in paths
        assert (REPO / "android" / "python" / "dlhelper").resolve() in paths

    def test_shared_layers_are_importable_from_single_shared_root(self):
        # 关键：仅把 shared 放进 sys.path 时，共享层（含 mobile 桥）也能工作，安卓挂载的正是这个包根。
        code = (
            "import sys; sys.path.insert(0, r'" + str((REPO / 'shared').resolve()) + "');"
            "import dlhelper; import dlhelper.adapters.netdisk as n;"
            "import dlhelper.app.parse; import dlhelper.ports.provider; import dlhelper.core.models;"
            "print(n.__file__)"
        )
        result = subprocess.run([__import__("sys").executable, "-c", code], capture_output=True, text=True, cwd=str(REPO))
        assert result.returncode == 0, result.stderr
        assert "shared" in result.stdout.replace("\\", "/") and "dlhelper" in result.stdout

    def test_old_top_level_names_alias_real_layered_implementations(self):
        # 旧名不再是复制逻辑的独立实现：别名到真实分层模块，monkeypatch 也作用在同一对象上。
        for old, new in (
            ("dlhelper.tray", "dlhelper.ui.tray"),
            ("dlhelper.picker", "dlhelper.ui.picker"),
            ("dlhelper.main_window", "dlhelper.ui.main_window"),
            ("dlhelper.login_panel", "dlhelper.ui.login_panel"),
            ("dlhelper.task_runner", "dlhelper.infra.task_runner"),
            ("dlhelper.downloader", "dlhelper.adapters.download.downloader"),
            ("dlhelper.ghd", "dlhelper.adapters.download.ghd"),
            ("dlhelper.flow", "dlhelper.app.flow"),
            ("dlhelper.single_instance", "dlhelper.infra.single_instance"),
            ("dlhelper.client_factory", "dlhelper.client_factory"),
        ):
            got = importlib.import_module(old)
            real = importlib.import_module(new)
            assert got is real, f"{old} 应直接别名到 {new}，不要保留复制实现的兼容垫片"

    def test_mobile_bridge_lives_under_android_root(self):
        import dlhelper.mobile as mobile

        assert Path(mobile.__file__).resolve() == (REPO / "android" / "python" / "dlhelper" / "mobile.py").resolve()


class TestBuildMountsShared:
    def test_pyinstaller_spec_mounts_shared_and_win64(self):
        spec = _read(REPO / "win64" / "dlhelper.spec")
        assert 'REPO = ROOT.parent' in spec
        assert 'REPO / "shared"' in spec
        assert 'REPO / "win64"' in spec
        # PyInstaller 静态分析按真实目录找子模块：spec 在打包前把两源根合成 build/_merged/dlhelper，
        # 且跳过与 shared 同名的 win64 顶层别名，避免覆盖真实实现。
        assert "_shutil.copytree(REPO / \"shared\" / \"dlhelper\", _MERGED_PKG)" in spec
        assert "_ALIAS_SHADOWS" in spec and "pathex = [str(_MERGED)]" in spec
        assert '"dlhelper.ui.tray"' in spec and '"dlhelper.adapters.download.ghd"' in spec

    def test_chaquopy_src_dirs_mount_shared_and_android_python(self):
        gradle = _read(REPO / "android" / "app" / "build.gradle.kts")
        assert "chaquopy" in gradle and "setSrcDirs" in gradle
        assert 'resolve("shared").absolutePath' in gradle
        assert 'resolve("android/python").absolutePath' in gradle
        assert '"../src"' not in gradle

    def test_ci_runs_tests_from_win64_and_release_uses_new_paths(self):
        tests_yml = _read(REPO / ".github" / "workflows" / "tests.yml")
        release_yml = _read(REPO / ".github" / "workflows" / "release.yml")
        assert "pytest win64/tests -q" in tests_yml
        assert "pytest win64/tests -q" in release_yml
        assert "uv run pyinstaller dlhelper.spec" not in release_yml
        assert "pyinstaller win64/dlhelper.spec" in release_yml

    def test_pyproject_hatch_package_root_is_shared(self):
        pyproject = _read(REPO / "pyproject.toml")
        assert 'packages = ["shared/dlhelper"]' in pyproject
        assert 'testpaths = ["win64/tests"]' in pyproject
        assert 'dl-helper = "dlhelper.cli:main"' in pyproject