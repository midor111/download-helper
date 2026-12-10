"""回归：打包产物必须带上百度网盘支持。

背景（真实事故）：dist/ 里的 exe 是 2026-11-23 构建的，而百度支持是 12-10 才加的，
于是源码测试全绿、dist 里的版本却完全没有百度能力——用户拿到的 exe 会对着百度链接
回「分享不存在」。根因是 spec 的 hiddenimports 是手写清单，漏一行就打不出来，
而漏了不会报错，只会静默缺少功能。

这条测试锁两件事：
  1. spec 的 hiddenimports 里真的列了百度的三个模块
  2. 命令行 --help 的描述不再只写「夸克」（用户第一眼看到的就是它）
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
    def test_help_text_lists_both_netdisks(self):
        cli = (repo_root() / "src/dlhelper/cli.py").read_text(encoding="utf-8")
        marker = 'description="'
        desc = cli.split(marker, 1)[1].split('"', 1)[0]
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
        cli = (repo_root() / "src/dlhelper/cli.py").read_text(encoding="utf-8")
        desc = cli.split('description="', 1)[1].split('"', 1)[0]
        assert "Baidu" in desc, (
            f"--help 描述 {desc!r} 缺少 ASCII 标识 Baidu；"
            "release.yml 的自检在 GBK 代码页下认不出中文，会误报产物不含百度"
        )
