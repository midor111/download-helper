"""回归：打包产物必须带上百度网盘支持，发版自检必须真的能拦住。

背景（真实事故一）：dist/ 里的 exe 是 2026-11-23 构建的，而百度支持是 12-10 才加的，
于是源码测试全绿、dist 里的版本却完全没有百度能力——用户拿到的 exe 会对着百度链接
回「分享不存在」。根因是 spec 的 hiddenimports 是手写清单，漏一行就打不出来，
而漏了不会报错，只会静默缺少功能。

背景（真实事故二）：release.yml 的 pwsh 步骤里跑了一个故意失败的命令当判据，
它的退出码留在 $LASTEXITCODE，被 PowerShell 当成步骤退出码，于是 notice 里明明
打印了「校验通过」，步骤仍报 exit code 1，发布白白失败。同一个文件踩过两次。

这条测试锁四件事：
  1. spec 的 hiddenimports 里真的列了百度的三个模块
  2. 命令行 --help 不再只写「夸克」，且带 CI 认得出的 ASCII 标识
  3. release.yml 真的会跑产物验证百度能力
  4. release.yml 的 pwsh 步骤以 exit 0 结尾
"""

from __future__ import annotations

from pathlib import Path


def repo_root() -> Path:
    """仓库根目录（不依赖当前工作目录，CI 上工作目录未必是仓库根）。"""
    return Path(__file__).resolve().parents[2]


# 百度支持的三个模块缺一不可：解析、纯函数、转存
BAIDU_MODULES = ("dlhelper.baidu", "dlhelper.baidu_parse", "dlhelper.baidu_transfer")


class TestSpecBundlesBaidu:
    def test_hiddenimports_cover_baidu(self):
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        hidden = spec.split("hiddenimports = [", 1)[1].split("]", 1)[0]
        missing = [m for m in BAIDU_MODULES if f'"{m}"' not in hidden]
        assert not missing, (
            f"dlhelper.spec 的 hiddenimports 缺少 {missing}；"
            "PyInstaller 打出来的 exe 会完全没有百度能力，且不会报任何错"
        )

    def test_extract_is_bundled(self):
        """extract 负责两个网盘的分流，缺了百度链接会被当成夸克。"""
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        assert '"dlhelper.extract"' in spec, (
            "spec 必须打包 dlhelper.extract，否则 netdisk_of() 失效，百度链接走夸克分支"
        )


class TestCliDescriptionMentionsBaidu:
    def _desc(self) -> str:
        cli = (repo_root() / "win64/dlhelper/cli/__init__.py").read_text(encoding="utf-8")
        return cli.split('description="', 1)[1].split('"', 1)[0]

    def test_help_text_lists_both_netdisks(self):
        desc = self._desc()
        assert "百度" in desc, (
            f"--help 描述是 {desc!r}，没提百度。用户第一眼看到的就是这行，"
            "只写夸克会让人以为不支持百度"
        )
        assert "夸克" in desc, f"--help 描述 {desc!r} 丢了夸克，原有能力不能被抹掉"

    def test_help_text_has_ascii_marker(self):
        """release 自检靠 ASCII 的 "Baidu" 判断产物能力。

        CI runner 默认代码页不是 UTF-8，中文会按 GBK 解码成乱码（已实测），
        所以自检只能认 ASCII。这行英文标识是给 CI 用的判据，不是装饰，
        顺手去掉就会让发布自检失效。
        """
        desc = self._desc()
        assert "Baidu" in desc, (
            f"--help 描述 {desc!r} 缺少 ASCII 标识 Baidu；"
            "release.yml 的自检在 GBK 代码页下认不出中文，会误报产物不含百度"
        )


class TestReleaseChecksArtifact:
    def test_workflow_runs_artifact_to_verify_baidu(self):
        """发版必须真的跑产物验百度，而不是只看源码或 spec。"""
        wf = (repo_root() / ".github/workflows/release.yml").read_text(encoding="utf-8")
        assert "mis_105" in wf, (
            "release.yml 没有用 errtype=mis_105 验证产物真的走了百度分支；"
            "只 grep 关键字不行，PYZ 里是压缩的"
        )
        assert "'Baidu'" in wf or '"Baidu"' in wf, (
            "release.yml 没有检查 --help 里的 ASCII 标识 Baidu"
        )


class TestWorkflowExitCode:
    """pwsh 步骤必须以 exit 0 结尾（真实踩过两次）。

    步骤里跑了故意失败的命令（为了拿错误码当判据），退出码留在 $LASTEXITCODE，
    PowerShell 就用它当整个步骤的退出码——notice 打印了「校验通过」，
    步骤仍报 exit code 1。注释拦不住，必须有机器检查。
    """

    def _steps(self) -> list[tuple[str, str]]:
        lines = (repo_root() / ".github/workflows/release.yml").read_text(
            encoding="utf-8"
        ).splitlines()
        steps: list[tuple[str, str]] = []
        name = ""
        i = 0
        while i < len(lines):
            stripped = lines[i].strip()
            if stripped.startswith("- name:"):
                name = stripped.split(":", 1)[1].strip()
            if stripped == "shell: pwsh":
                j = i + 1
                while j < len(lines) and not lines[j].strip().startswith("run:"):
                    j += 1
                if j < len(lines):
                    body: list[str] = []
                    k = j + 1
                    while k < len(lines):
                        cur = lines[k].strip()
                        if cur.startswith("- ") and not cur.startswith("- name:"):
                            break
                        if cur.startswith("- name:"):
                            break
                        body.append(lines[k])
                        k += 1
                    steps.append((name, chr(10).join(body)))
                    i = k
                    continue
            i += 1
        return steps

    def test_pwsh_steps_end_with_explicit_exit_zero(self):
        steps = self._steps()
        assert steps, "没解析到任何 shell: pwsh 步骤，检查本测试的解析逻辑"

        bad = []
        for name, body in steps:
            tail = [ln.strip() for ln in body.splitlines() if ln.strip()]
            if "exit 1" in body and (not tail or tail[-1] != "exit 0"):
                bad.append(name)

        assert not bad, (
            f"这些 pwsh 步骤没有以 exit 0 结尾：{bad}。"
            "步骤内跑过的命令会把 $LASTEXITCODE 留给 PowerShell 当步骤退出码，"
            "即使检查全部通过也会被判失败（实测踩过两次）"
        )

# ---------------------------------------------------------------------------
# 产物内容断言（2026-12-11 新增）
#
# 背景（真实事故三）：dlhelper.spec 的 excludes 里写了 QtQuick/QtQml/QtPdf，
# 但产物 _internal/PySide6 下这些 DLL 一个不少，还带着 99 个 .qm 翻译文件，
# 合计 27.6MB 垃圾。根因是 excludes 只作用于 Python 模块导入，
# 对 DLL 这类二进制依赖完全无效——必须走 _prune() 的关键字表。
#
# 这个洞能活到今天，唯一原因是没有任何 CI 步骤检查产物内容：
# release.yml 只查了 icon.ico 存在和 --help 里有 Baidu。
# 下面这些断言就是补这个洞，防止修完之后再漏回来。
# ---------------------------------------------------------------------------

# 这些 DLL 是 Qt 的 QML/Quick/PDF 运行时，本项目界面只用 QtWidgets
# （theme.py / file_row.py），一个都不需要。
FORBIDDEN_QT_DLLS = (
    "qt6quick",
    "qt6qml",
    "qt6pdf",
    "qt6virtualkeyboard",
)


def _internal_dirs() -> list[Path]:
    """所有已构建的 _internal 目录；没构建过就返回空。"""
    dist = repo_root() / "dist"
    if not dist.is_dir():
        return []
    return sorted(p for p in dist.glob("*/_internal") if p.is_dir())


class TestSpecPrunesQtBinaries:
    """spec 必须真的能剔除 Qt 大件，而不是只在 excludes 里写一行骗自己。"""

    def test_drop_keywords_cover_qt(self):
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        block = spec.split("_DROP_BINARY_KEYWORDS = (", 1)[1].split(")", 1)[0]
        missing = [d for d in FORBIDDEN_QT_DLLS if d not in block.lower()]
        assert not missing, (
            f"_DROP_BINARY_KEYWORDS 没有覆盖 {missing}。"
            "excludes 对 DLL 无效（实测 2026-12-11：写了 excludes，产物里 21.2MB 一个没少），"
            "只有 _prune() 按文件名剔除才生效"
        )

    def test_excludes_alone_is_not_trusted(self):
        """excludes 里保留这些名字没问题，但不能只靠它。

        这条测试的意义是记录「为什么还要 _prune」：两者同时存在时，
        断言 _prune 的关键字表在，防止有人看到 excludes 以为已经处理过、
        把 _prune 里的关键字删掉。
        """
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        assert "_DROP_BINARY_KEYWORDS" in spec
        prune_calls = spec.count("_prune(a_")
        assert prune_calls >= 2, (
            f"_prune 只被调用了 {prune_calls} 次；两个入口（cli / tray）都要调用，"
            "漏掉任何一个那个包就会带回 21.2MB 的 Qt 垃圾"
        )


class TestTranslationPruned:
    """99 个 .qm 共 6.7MB，中文界面只需要 qtbase_zh_*。"""

    def test_prune_keeps_only_chinese_translations(self):
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        assert "pyside6/translations/" in spec, (
            "spec 没有处理 PySide6/translations，99 个语言文件会全部打进包（6.7MB）"
        )
        assert "qtbase_zh" in spec, (
            "裁剪 translations 时必须保留 qtbase_zh_*，否则中文按钮/对话框变成英文"
        )


#: 2026-12-11 OCR 换栈后，这些必须**不在**产物里。
#: 它们原来是 189MB 的体积大头，换栈后留着就是没真的换干净。
FORBIDDEN_OCR_STACK = ("cv2", "onnxruntime", "rapidocr_onnxruntime", "numpy", "numpy.libs")


class TestOcrStackReplaced:
    """产物里不许残留旧的 OCR 栈。

    背景：换栈时只改 `pyproject.toml` 是不够的——旧包还在 venv 里，
    PyInstaller 照样收集。实测第一版产物仍是 182.9MB，numpy 26MB 还在。
    必须真的 `uv pip uninstall`，并在 spec 的 excludes 里兜底。
    """

    def test_spec_excludes_old_ocr_stack(self):
        spec = (repo_root() / "win64" / "dlhelper.spec").read_text(encoding="utf-8")
        block = spec.split("excludes = [", 1)[1].split("]", 1)[0]
        missing = [m for m in FORBIDDEN_OCR_STACK if f'"{m}"' not in block]
        assert not missing, (
            f"spec 的 excludes 没排除 {missing}。"
            "它们已不在运行时依赖里，但可能被 pytest 等 dev 依赖拉进来"
        )

    def test_built_output_has_no_old_stack(self):
        dirs = _internal_dirs()
        if not dirs:
            import pytest

            pytest.skip("dist/ 还没构建，跳过产物断言")

        offenders: dict[str, list[str]] = {}
        for internal in dirs:
            found = [n for n in FORBIDDEN_OCR_STACK if (internal / n).exists()]
            if found:
                offenders[str(internal)] = found

        assert not offenders, (
            f"产物里仍有旧 OCR 栈：{offenders}。"
            "说明依赖没真的卸载，或 spec 的 excludes 没生效。重新构建再验"
        )

    def test_built_output_has_new_stack(self):
        dirs = _internal_dirs()
        if not dirs:
            import pytest

            pytest.skip("dist/ 还没构建，跳过产物断言")

        # 用入口名区分：CLI 版按设计裁掉 OCR（_CLI_DROP_KEYWORDS），
        # doctor 报「OCR 缺失」是预期行为，不是 bug。
        gui_dirs = [d for d in dirs if d.parent.name == "DownloadHelper"]
        if not gui_dirs:
            import pytest

            pytest.skip("没有 GUI 版产物")

        for internal in gui_dirs:
            assert (internal / "zxingcpp").exists(), f"{internal} 缺 zxing-cpp"
            assert (internal / "tesserocr").exists(), f"{internal} 缺 tesserocr"
            tessdata = internal / "assets" / "tessdata"
            assert tessdata.is_dir(), f"{internal} 缺 tessdata 语言包"
            assert any(tessdata.glob("chi_sim.traineddata")), (
                f"{internal}/assets/tessdata 缺 chi_sim，OCR 会报「找不到语言包」"
            )


class TestBuiltArtifactsAreClean:
    """对已构建产物做内容断言。没构建就跳过（CI 在构建后跑）。"""

    def test_no_forbidden_qt_dlls_in_built_output(self):
        dirs = _internal_dirs()
        if not dirs:
            import pytest

            pytest.skip("dist/ 还没构建，跳过产物断言")

        offenders: dict[str, list[str]] = {}
        for internal in dirs:
            pyside = internal / "PySide6"
            if not pyside.is_dir():
                continue
            found = [
                p.name
                for p in pyside.iterdir()
                if p.is_file() and p.name.lower() in {
                    f"{d}.dll" for d in FORBIDDEN_QT_DLLS
                }
            ]
            if found:
                offenders[str(internal)] = found

        assert not offenders, (
            f"产物里仍有被裁剪的 Qt DLL：{offenders}。"
            "说明 spec 改了但没重新构建（dist/ 不会自动更新），"
            "或者 _prune 的关键字没匹配上。重新跑 pyinstaller 再验"
        )

    def test_translations_are_trimmed(self):
        dirs = _internal_dirs()
        if not dirs:
            import pytest

            pytest.skip("dist/ 还没构建，跳过产物断言")

        bloated: dict[str, int] = {}
        for internal in dirs:
            trans = internal / "PySide6" / "translations"
            if not trans.is_dir():
                continue
            count = len(list(trans.glob("*.qm")))
            if count > 5:
                bloated[str(internal)] = count

        assert not bloated, (
            f"产物里 Qt 翻译文件没被裁剪：{bloated}（每个包 6.7MB）。"
            "中文界面只需要 qtbase_zh_*"
        )
