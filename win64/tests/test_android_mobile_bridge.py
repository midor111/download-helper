"""mobile 桥接层的语义约束（与界面文案、界面行为直接相关）。

这几个断言守的都是「说了不该说的话」这类问题：

1. share_ok 的说明必须与「系统分享」这个通道一致。曾经写的是「分享给 GD 只能
   传纯链接」，可后来改走桥接（create_task 带 headers）了，文案就过期了——
   界面上会告诉用户「百度下不动」，而实际上桥接是能下的。

2. 手机端的能力缺口要能被界面拿到（limit 字段），不能只写在文档里。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from dlhelper import mobile  # noqa: E402
from dlhelper.ports.provider import registry  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_registry():
    """用完把注册表恢复原状。

    为什么必须这么做（真实踩到）：mobile.extract() 会调 _ensure_registered()，
    把六个内置网盘注册进全局 registry。而 win64/tests/test_baidu.py 里有一条用例
    依赖「注册表为空、于是 make_client 退回 QuarkClient」的兜底行为。
    于是跑全量测试时它会突然红，单独跑又绿——典型的跨用例状态泄漏。

    这里不是绕着测试改，而是让本文件对全局状态保持零副作用。
    """
    saved = list(registry._factories)
    saved_flag = mobile._REGISTERED
    yield
    # 用 clear() 而不是切片赋值：注册表将来若换成别的前端，切片赋值会静默失效。
    registry.clear()
    for factory in saved:
        registry.register(factory)
    # 模块级缓存标志也要还原：只清注册表不改它，下一次 ensure 会以为已经注册好，
    # 「恢复原状」其实没恢复——这个坑我先踩了一遍，靠下面这条测试钉住。
    mobile._REGISTERED = saved_flag


def test_fixture_restores_registry_exactly():
    """自检：这条测试守的是上面那个 fixture 真的把状态还回去了。

    没有它的话，「恢复」写错了也看不出来，只会在别的文件里偶发红灯。
    """
    before = list(registry._factories)
    before_flag = mobile._REGISTERED
    mobile._ensure_registered()
    assert len(registry._factories) > len(before), "注册后应当比原来多"
    # 手动模拟 fixture 的收尾
    registry.clear()
    for factory in before:
        registry.register(factory)
    mobile._REGISTERED = before_flag
    assert list(registry._factories) == before
    assert mobile._REGISTERED == before_flag


def _extract(text: str) -> dict:
    return json.loads(mobile.extract(text))


class TestSixNetdisksRecognised:
    """六个网盘各一条真实形态的链接，识别不准就等于那个网盘没支持。"""

    CASES = [
        ("https://pan.quark.cn/s/e7e9d4847ff7", "quark"),
        ("https://pan.baidu.com/s/1AbCdEf", "baidu"),
        ("https://drive.uc.cn/s/def456", "uc"),
        ("https://www.feijipan.com/s/AbCdEf9", "feijipan"),
        ("https://www.ilanzou.com/s/abc123", "ilanzou"),
        ("https://wwi.lanzoup.com/iAbCd12", "lanzou"),
    ]

    def test_all_six_are_recognised(self):
        for url, expected in self.CASES:
            got = _extract(url)
            assert got["ok"], "识别失败：" + url
            assert got["shares"], "没有识别出分享：" + url
            assert got["shares"][0]["netdisk"] == expected, url + " 认错了网盘"

    def test_ilanzou_is_not_claimed_by_lanzou(self):
        """ilanzou.com 含 lanzou，排除规则一旦失效，优享会被认成普通蓝奏云。"""
        got = _extract("https://www.ilanzou.com/s/abc123")
        assert got["shares"][0]["netdisk"] == "ilanzou"


class TestShareChannelSemantics:
    def test_header_free_netdisks_are_share_ok(self):
        for name in ("quark", "uc", "lanzou", "ilanzou", "feijipan"):
            ok, note = mobile._link_report(name)
            assert ok, name + " 的直链无需请求头，系统分享也应可用"
            assert note == ""

    def test_baidu_explains_it_needs_the_bridge(self):
        ok, note = mobile._link_report("baidu")
        assert not ok
        # 关键：文案要指向桥接这条真正的出路，而不是断言「只能传纯链接」
        assert "桥接" in note, "百度需要头的说明必须指向桥接，否则用户不知道该怎么办"
        assert "Cookie" in note


class TestMobileLimits:
    def test_baidu_large_file_limit_is_reported(self):
        assert "转存" in mobile.limits_of("baidu")

    def test_header_free_netdisks_have_no_limit(self):
        for name in ("quark", "uc", "lanzou", "ilanzou", "feijipan"):
            assert mobile.limits_of(name) == ""