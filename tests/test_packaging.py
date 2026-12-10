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
    return Path(__file__).resolve().parents[1]


# 百度支持的三个模块缺一不可：解析、纯函数、转存
BAIDU_MODULES = ("dlhelper.baidu", "dlhelper.baidu_parse", "dlhelper.baidu_transfer")


class TestSpecBundlesBaidu:
    def test_hiddenimports_cover_baidu(self):
        spec = (repo_root() / "dlhelper.spec").read_text(encoding="utf-8")
        hidden = spec.split("hiddenimports = [", 1)[1].split("]", 1)[0]
        missing = [m for m in BAIDU_MODULES if f'"{m}"' not in hidden]
        assert not missing, (
            f"dlhelper.spec 的 hiddenimports 缺少 {missing}；"
            "PyInstaller 打出来的 exe 会完全没有百度能力，且不会报任何错"
        )

    def test_extract_is_bundled(self):
        """extract 负责两个网盘的分流，缺了百度链接会被当成夸克。"""
        spec = (repo_root() / "dlhelper.spec").read_text(encoding="utf-8")
        assert '"dlhelper.extract"' in spec, (
            "spec 必须打包 dlhelper.extract，否则 netdisk_of() 失效，百度链接走夸克分支"
        )


class TestCliDescriptionMentionsBaidu:
    def _desc(self) -> str:
        cli = (repo_root() / "src/dlhelper/cli.py").read_text(encoding="utf-8")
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
