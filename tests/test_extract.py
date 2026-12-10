"""输入解析层测试：链接与提取码提取（完全离线）。"""

from __future__ import annotations

import pytest

from dlhelper.extract import ShareRef, extract_from_text


class TestShareLink:
    def test_real_quark_copy(self) -> None:
        text = (
            "我用夸克网盘给你分享了「夸克网盘使用指南.pdf」，点击链接或复制整段内容，"
            "打开「夸克APP」即可获取。 /~c9033cURCn~:/ 链接：https://pan.quark.cn/s/e7e9d4847ff7"
        )
        result = extract_from_text(text)
        assert result.ok
        assert result.items[0].key == "e7e9d4847ff7"
        assert result.items[0].password == ""

    def test_bare_link(self) -> None:
        result = extract_from_text("https://pan.quark.cn/s/abc12345")
        assert result.ok
        assert result.items[0].key == "abc12345"

    def test_multiple_links(self) -> None:
        result = extract_from_text(
            "https://pan.quark.cn/s/aaa11111 和 https://pan.quark.cn/s/bbb22222"
        )
        assert result.ok
        assert len(result.items) == 2
        assert {r.key for r in result.items} == {"aaa11111", "bbb22222"}

    def test_duplicate_links_deduped(self) -> None:
        result = extract_from_text(
            "https://pan.quark.cn/s/same1234 https://pan.quark.cn/s/same1234"
        )
        assert len(result.items) == 1

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "   ",
            "这是一段普通文字，没有任何链接",
            "https://pan.baidu.com/s/xyz123",
            "https://www.aliyundrive.com/s/abc",
            "pan.quark.cn",  # 缺少 /s/
        ],
    )
    def test_rejects_non_quark(self, text: str) -> None:
        assert not extract_from_text(text).ok

    def test_reason_is_helpful(self) -> None:
        result = extract_from_text("没有链接")
        assert "网盘分享链接" in result.reason


class TestPassword:
    def test_chinese_label(self) -> None:
        result = extract_from_text("https://pan.quark.cn/s/abc12345 提取码：ab12")
        assert result.items[0].password == "ab12"

    def test_colon_variants(self) -> None:
        for sep in (":", "：", " "):
            result = extract_from_text(f"https://pan.quark.cn/s/abc12345 提取码{sep}zz99")
            assert result.items[0].password == "zz99", sep

    def test_url_query_pwd(self) -> None:
        result = extract_from_text("https://pan.quark.cn/s/abc12345?pwd=zz99")
        assert result.items[0].password == "zz99"

    def test_four_digit_is_valid(self) -> None:
        """夸克常见 4 位数字提取码，不能误判为年份。"""
        result = extract_from_text("https://pan.quark.cn/s/abc12345 提取码：2023")
        assert result.items[0].password == "2023"

    def test_long_digits_rejected(self) -> None:
        result = extract_from_text("https://pan.quark.cn/s/abc12345 提取码：20241123")
        assert result.items[0].password == ""

    def test_mixed_password(self) -> None:
        result = extract_from_text("https://pan.quark.cn/s/abc12345 密码：a1b2c3")
        assert result.items[0].password == "a1b2c3"

    def test_password_before_link(self) -> None:
        result = extract_from_text("提取码 abcd 链接：https://pan.quark.cn/s/abc12345")
        assert result.items[0].password == "abcd"

    def test_no_password_when_far_away(self) -> None:
        text = (
            "https://pan.quark.cn/s/abc12345"
            + " 填充" * 40
            + " 提取码：abcd"
        )
        result = extract_from_text(text)
        assert result.items[0].password == ""

    def test_multiple_links_each_get_own_password(self) -> None:
        text = (
            "https://pan.quark.cn/s/aaa11111 提取码：pswd "
            "https://pan.quark.cn/s/bbb22222 提取码：wdsp"
        )
        result = extract_from_text(text)
        mapping = {r.key: r.password for r in result.items}
        assert mapping["aaa11111"] == "pswd"
        assert mapping["bbb22222"] == "wdsp"


class TestShareRef:
    def test_url(self) -> None:
        assert ShareRef("k1").url == "https://pan.quark.cn/s/k1"

    def test_equality_and_hash(self) -> None:
        a, b = ShareRef("k1", "p1"), ShareRef("k1", "p1")
        assert a == b
        assert len({a, b}) == 1

    def test_inequality_on_password(self) -> None:
        assert ShareRef("k1", "p1") != ShareRef("k1", "p2")

    def test_str_includes_password(self) -> None:
        assert "p1" in str(ShareRef("k1", "p1"))


class TestSourceTracking:
    def test_source_recorded(self) -> None:
        result = extract_from_text("https://pan.quark.cn/s/abc12345", source="image")
        assert result.items[0].source == "image"
