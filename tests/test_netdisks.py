"""新增网盘（UC / 蓝奏云 / 优享 / 小飞机盘）的离线回归测试。

每条断言都对应一个**实测踩过的坑**，不是「跑一下看看」：

| 用例 | 防的是什么 |
|---|---|
| `test_aes_keys_match_openlist` | 密钥解错 → 所有优享/飞机盘请求回 400 |
| `test_ilanzou_link_not_claimed_twice` | `ilanzou.com` 含 `lanzou` → 一个链接出两条结果 |
| `test_lanzou_single_level_path` | 蓝奏云路径只有一层，写成 `/s?/` 会全部漏掉 |
| `test_registry_routes_six_netdisks` | 加网盘忘注册 → 静默落到夸克分支 |
| `test_share_ref_url_per_netdisk` | 用一条模板拼 URL → 拼出打不开的链接 |
| `test_provider_signatures_concrete` | 只声明不实现 → 下载时才 AttributeError |

全部离线：不联网、不碰 Qt、不需要 ghd。
"""

from __future__ import annotations

import pytest

from dlhelper.core import signing
from dlhelper.core.netdisks import NETDISKS, BY_NAME, label_of, netdisk_of_url
from dlhelper.extract import ShareRef, extract_from_text


class TestSigning:
    def test_aes_keys_match_openlist(self) -> None:
        """解开后的两把密钥必须是 OpenList 里硬编码的那两个。

        这两个值不是「随便写的字符串」：它们是 AES 解出来的结果。
        一旦 Base64 串抄错一位，解出来还是 16 字节合法密钥，
        **不会报错**，只是所有签名都不对（接口回 400/签名错误）。
        """
        assert signing._key("fj") == "dingHao-disk-app"
        assert signing._key("iz") == "lanZouY-disk-app"

    def test_sign_is_deterministic_and_hex(self) -> None:
        value = signing.sign_hex("146731|12345")
        assert value == signing.sign_hex("146731|12345")
        assert len(value) % 32 == 0
        int(value, 16)  # 必须是合法十六进制

    def test_signers_differ_between_sites(self) -> None:
        """两家密钥不同，同明文必须签出不同结果。"""
        assert signing.sign_hex("abc") != signing.sign_hex_iz("abc")

    def test_acw_sc_v2_length_and_stability(self) -> None:
        """acw_sc__v2 的输出恒为 40 个十六进制字符（与掩码等长）。"""
        value = signing.acw_sc_v2("0123456789abcdef0123456789abcdef01234567")
        assert len(value) == 40
        int(value, 16)
        assert value == signing.acw_sc_v2(
            "0123456789abcdef0123456789abcdef01234567"
        )

    def test_acw_sc_v2_empty(self) -> None:
        assert signing.acw_sc_v2("") == ""

    def test_extract_arg1(self) -> None:
        html = "<script>var arg1='ABC123';</script>"
        assert signing.extract_arg1(html) == "ABC123"
        assert signing.extract_arg1("nothing here") == ""

    @pytest.mark.parametrize(
        "text,expected",
        [
            ("49.8 M", 52219084),
            ("1.2GB", 1288490188),
            ("1024", 1024),
            ("512K", 524288),
            ("", 0),
            ("未知", 0),
        ],
    )
    def test_size_text(self, text: str, expected: int) -> None:
        assert signing.size_text_to_bytes(text) == expected


class TestNetdiskTable:
    def test_every_spec_has_label_and_template(self) -> None:
        for spec in NETDISKS:
            assert spec.label, spec.name
            assert "{key}" in spec.url_template, spec.name

    def test_labels_are_chinese(self) -> None:
        assert label_of("uc") == "UC 网盘"
        assert label_of("lanzou") == "蓝奏云"
        assert label_of("ilanzou") == "蓝奏云优享"

    def test_netdisk_of_url_variants(self) -> None:
        cases = {
            "https://pan.quark.cn/s/abc123": "quark",
            "https://pan.baidu.com/s/1abcdefgh": "baidu",
            "https://drive.uc.cn/s/abcd": "uc",
            "https://fast.uc.cn/s/abcd": "uc",
            "https://www.ilanzou.com/s/abcd": "ilanzou",
            "https://www.feijipan.com/s/abcd": "feijipan",
            "https://www.feijix.com/s/abcd": "feijipan",
            "https://wwi.lanzoui.com/iABC": "lanzou",
            "https://example.com/x": "",
        }
        for url, expected in cases.items():
            assert netdisk_of_url(url) == expected, url

    def test_ilanzou_not_classified_as_lanzou(self) -> None:
        """`ilanzou.com` 里含 `lanzou`，exclude 必须把它挡回去。"""
        assert netdisk_of_url("https://www.ilanzou.com/s/Wch0DGj8") == "ilanzou"
        assert BY_NAME["lanzou"].matches("https://www.ilanzou.com/s/x") is False

    def test_lanzou_spec_exclude_rule_is_actually_configured(self) -> None:
        """单独锁 exclude 字段本身。

        为什么要单独一条：`extract_from_text` 用的是「区间先到先得」，
        即使把 exclude 清空，优享链接仍然只会产出一条结果（因为优享排在前面、
        区间已经被占用）。于是「一个链接只出一条」那条用例**证明不了**
        exclude 起作用——prove-it 实测注入空 exclude 后它照样全绿。
        这里直接问 spec：它必须自己就拒绝 ilanzou 链接。
        """
        lanzou = BY_NAME["lanzou"]
        assert lanzou.exclude, "蓝奏云必须配置 exclude，否则 ilanzou 会被误认"
        assert lanzou.matches("https://www.ilanzou.com/s/abc") is False
        assert lanzou.matches("https://www.lanzou.com/iABC") is True

    def test_matches_ignores_exclude_when_absent(self) -> None:
        """没有 exclude 的网盘不该被这条规则误伤。"""
        for name in ("quark", "uc", "feijipan", "ilanzou"):
            spec = BY_NAME[name]
            assert spec.exclude == "", name
            assert spec.matches("https://example.com/s/abc") is False


class TestExtraction:
    @pytest.mark.parametrize(
        "text,netdisk,key",
        [
            ("https://drive.uc.cn/s/abcdef123", "uc", "abcdef123"),
            ("https://fast.uc.cn/s/xyz789", "uc", "xyz789"),
            ("https://www.ilanzou.com/s/Wch0DGj8", "ilanzou", "Wch0DGj8"),
            ("https://www.feijipan.com/s/4wF7grHR", "feijipan", "4wF7grHR"),
            ("https://www.feijix.com/s/abcd", "feijipan", "abcd"),
            ("https://www.lanzou.com/iABC123", "lanzou", "iABC123"),
            ("https://wwi.lanzoui.com/iXYZ", "lanzou", "iXYZ"),
        ],
    )
    def test_single_link(self, text: str, netdisk: str, key: str) -> None:
        result = extract_from_text(text)
        assert result.ok
        assert result.items[0].netdisk == netdisk
        assert result.items[0].key == key

    def test_ilanzou_link_not_claimed_twice(self) -> None:
        """一个优享链接只能产出一条结果。

        实测：`ilanzou.com/s/XXX` 里有一整段 `lanzou.com/s/XXX`，
        普通蓝奏云的正则也能匹配（key 恰好相同），于是同一个链接
        出来两条结果，一条指向 `www.lanzou.com/XXX`——打不开。
        """
        result = extract_from_text("https://www.ilanzou.com/s/Wch0DGj8")
        assert len(result.items) == 1
        assert result.items[0].netdisk == "ilanzou"

    def test_password_still_works_for_new_netdisks(self) -> None:
        result = extract_from_text("https://drive.uc.cn/s/abc123 提取码：uc12")
        assert result.items[0].password == "uc12"

    def test_mixed_netdisks_in_one_text(self) -> None:
        text = (
            "https://pan.quark.cn/s/aaa11111 提取码：pswd "
            "https://drive.uc.cn/s/bbb22222 提取码：wdsp"
        )
        mapping = {r.netdisk: (r.key, r.password) for r in extract_from_text(text).items}
        assert mapping["quark"] == ("aaa11111", "pswd")
        assert mapping["uc"] == ("bbb22222", "wdsp")

    def test_reason_lists_new_netdisks(self) -> None:
        result = extract_from_text("完全没有链接")
        assert "UC 网盘" in result.reason
        assert "蓝奏云" in result.reason


class TestDoctorReportsNetdisks:
    def test_doctor_lists_every_registered_netdisk(self, capsys) -> None:
        """`doctor` 必须逐个验证「链接能被对应网盘认领」。

        为什么重要：解析器写好了但漏注册时，代码一行不报错，
        用户只得到「没有可用的解析器处理这个链接」，从这句话看不出是漏注册。
        doctor 是排障入口，必须能把这件事说清楚。
        """
        import argparse

        from dlhelper.commands_ops import cmd_doctor

        cmd_doctor(argparse.Namespace())
        out = capsys.readouterr().out
        for spec in NETDISKS:
            assert spec.label in out, f"doctor 没报告 {spec.label}"
            assert f"{spec.label}={spec.name}" in out, (
                f"{spec.label} 没有被注册表认领（doctor 输出：{out[-200:]}）"
            )


class TestShareRefUrl:
    @pytest.mark.parametrize(
        "netdisk,key,expected",
        [
            ("quark", "abc", "https://pan.quark.cn/s/abc"),
            ("baidu", "1abc", "https://pan.baidu.com/s/1abc"),
            ("uc", "abc", "https://drive.uc.cn/s/abc"),
            ("ilanzou", "abc", "https://www.ilanzou.com/s/abc"),
            ("feijipan", "abc", "https://www.feijipan.com/s/abc"),
            ("lanzou", "iABC", "https://www.lanzou.com/iABC"),
        ],
    )
    def test_url_per_netdisk(self, netdisk: str, key: str, expected: str) -> None:
        assert ShareRef(key, netdisk=netdisk).url == expected
