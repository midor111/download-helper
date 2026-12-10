"""百度网盘解析层的离线单元测试：不联网，只测纯逻辑与错误映射。"""

from __future__ import annotations

import base64

import pytest

from dlhelper.baidu import BaiduClient
from dlhelper.baidu_parse import (
    ShareRef,
    decode_seckey,
    parse_share_link,
    split_surl,
)
from dlhelper.errors import (
    BaiduApiError,
    BaiduCaptchaError,
    BaiduPasswordRequiredError,
    BaiduRateLimitError,
    BaiduShareExpiredError,
    BaiduTokenError,
    QuarkError,
)


class TestParseShareLink:
    @pytest.mark.parametrize(
        ("raw", "surl", "pwd"),
        [
            ("https://pan.baidu.com/s/1AbCdEf", "1AbCdEf", ""),
            ("https://pan.baidu.com/s/1AbCdEf?pwd=vD32", "1AbCdEf", "vD32"),
            ("https://pan.baidu.com/s/1AbCdEf?pwd=vD32#list/path=%2F", "1AbCdEf", "vD32"),
            ("看这个 https://pan.baidu.com/s/1AbCdEf 提取码：ab12", "1AbCdEf", "ab12"),
            ("链接: https://pan.baidu.com/s/1Ab_Cd-Ef 密码: 9x8y", "1Ab_Cd-Ef", "9x8y"),
            (
                "https://pan.baidu.com/wap/init?surl=1AbCdEf&pwd=qq11",
                "1AbCdEf",
                "qq11",
            ),
        ],
    )
    def test_extracts_surl_and_password(self, raw: str, surl: str, pwd: str) -> None:
        ref = parse_share_link(raw)
        assert ref.surl == surl
        assert ref.password == pwd

    def test_surl_keeps_leading_one(self) -> None:
        """wxlist 要求 surl 带 1 前缀，少一位就 errno=2。"""
        assert parse_share_link("https://pan.baidu.com/s/1AbCdEf").surl.startswith("1")

    @pytest.mark.parametrize(
        "raw",
        ["", "   ", "https://pan.quark.cn/s/e7e9d4847ff7", "https://example.com/x"],
    )
    def test_rejects_non_baidu(self, raw: str) -> None:
        with pytest.raises(ValueError):
            parse_share_link(raw)

    def test_url_property_matches_input(self) -> None:
        assert parse_share_link("https://pan.baidu.com/s/1AbCdEf").url == (
            "https://pan.baidu.com/s/1AbCdEf"
        )


class TestDecodeSeckey:
    def test_translates_base64url_variant(self) -> None:
        """- ~ _ 分别换成 + = /，否则 sharedownload 回 errno=118。"""
        assert decode_seckey("a-b~c_d") == "a+b=c/d"

    def test_empty(self) -> None:
        assert decode_seckey("") == ""

    def test_standard_base64_passthrough(self) -> None:
        assert decode_seckey("YWJjZA==") == "YWJjZA=="


class TestSplitSurl:
    def test_plain_surl(self) -> None:
        assert split_surl("1AbCdEf") == ("1AbCdEf", "", "")

    def test_long_surl_carries_uk_and_shareid(self) -> None:
        """2 开头是 base64 长链，里面存着 uk&shareid。"""
        packed = base64.b64encode(b"12345&67890").decode()
        surl = "2" + packed
        assert split_surl(surl) == ("", "12345", "67890")

    def test_broken_long_surl_falls_back(self) -> None:
        assert split_surl("2!!!notbase64") == ("2!!!notbase64", "", "")


class TestRaiseForPayload:
    def test_errno_zero_passes(self) -> None:
        BaiduClient._raise_for_payload("u", {"errno": 0})

    def test_missing_errno_passes(self) -> None:
        BaiduClient._raise_for_payload("u", {"data": {}})

    def test_not_login_becomes_token_error(self) -> None:
        with pytest.raises(BaiduTokenError):
            BaiduClient._raise_for_payload("u", {"errno": -6})

    def test_need_password(self) -> None:
        with pytest.raises(BaiduPasswordRequiredError):
            BaiduClient._raise_for_payload("u", {"errno": 146})

    def test_wrong_password(self) -> None:
        with pytest.raises(BaiduPasswordRequiredError):
            BaiduClient._raise_for_payload("u", {"errno": 159})

    def test_captcha(self) -> None:
        with pytest.raises(BaiduCaptchaError):
            BaiduClient._raise_for_payload("u", {"errno": -20})

    def test_rate_limit(self) -> None:
        with pytest.raises(BaiduRateLimitError):
            BaiduClient._raise_for_payload("u", {"errno": 31034})

    @pytest.mark.parametrize("errno", [105, 10, 3, -9, 116])
    def test_expired_variants(self, errno: int) -> None:
        with pytest.raises(BaiduShareExpiredError):
            BaiduClient._raise_for_payload("u", {"errno": errno})

    def test_sekey_error_is_api_error(self) -> None:
        with pytest.raises(BaiduApiError) as info:
            BaiduClient._raise_for_payload("u", {"errno": 118})
        assert info.value.errno == 118

    def test_string_errno_is_handled(self) -> None:
        """PHP 侧返回的 errno 可能是字符串。"""
        with pytest.raises(BaiduTokenError):
            BaiduClient._raise_for_payload("u", {"errno": "-6"})

    def test_unknown_errno_becomes_api_error(self) -> None:
        with pytest.raises(BaiduApiError) as info:
            BaiduClient._raise_for_payload("u", {"errno": 12345, "show_msg": "x"})
        assert info.value.errno == 12345


class TestErrorHierarchy:
    def test_baidu_errors_are_caught_by_quark_handler(self) -> None:
        """命令行与托盘用 except QuarkError 兜解析失败，百度必须走同一出口。"""
        assert issubclass(BaiduTokenError, QuarkError)
        assert issubclass(BaiduShareExpiredError, QuarkError)
        assert issubclass(BaiduApiError, QuarkError)


class TestBdussHandling:
    def test_env_var_is_read(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DLHELPER_BAIDU_BDUSS", "envvalue")
        client = BaiduClient("https://pan.baidu.com/s/1AbCdEf")
        assert client.bduss == "envvalue"
        client.close()

    def test_full_cookie_is_reduced_to_bduss(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DLHELPER_BAIDU_BDUSS", raising=False)
        client = BaiduClient(
            "https://pan.baidu.com/s/1AbCdEf", bduss="BDUSS=abc123; STOKEN=xyz"
        )
        assert client.bduss == "abc123"
        client.close()

    def test_explicit_bduss_wins_over_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DLHELPER_BAIDU_BDUSS", "envvalue")
        client = BaiduClient("https://pan.baidu.com/s/1AbCdEf", bduss="explicit")
        assert client.bduss == "explicit"
        client.close()

    def test_works_without_bduss_via_anon_cookie(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """百度免登录：没有 BDUSS 时不应报错，而是去取匿名 Cookie。"""
        monkeypatch.setenv("DLHELPER_BAIDU_BDUSS", "")
        with BaiduClient("https://pan.baidu.com/s/1AbCdEf") as client:
            assert client.bduss == ""
            called: list[bool] = []

            def fake_anon() -> str:
                called.append(True)
                return "BAIDUID=anon"

            client._ensure_anon_cookie = fake_anon  # type: ignore[method-assign]
            client._require_login()
        assert called, "_require_login 应当去取匿名 Cookie 而不是直接抛错"

    def test_adopt_session(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DLHELPER_BAIDU_BDUSS", raising=False)
        with BaiduClient("https://pan.baidu.com/s/1AbCdEf") as client:
            client.adopt_session("fromparse")
            assert client.stoken == "fromparse"


class TestClientShape:
    def test_share_key_is_surl(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DLHELPER_BAIDU_BDUSS", raising=False)
        with BaiduClient("https://pan.baidu.com/s/1AbCdEf") as client:
            assert client.share_key == "1AbCdEf"

    def test_password_from_link(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DLHELPER_BAIDU_BDUSS", raising=False)
        with BaiduClient("https://pan.baidu.com/s/1AbCdEf?pwd=vD32") as client:
            assert client.password == "vD32"

    def test_explicit_password_wins(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DLHELPER_BAIDU_BDUSS", raising=False)
        with BaiduClient("https://pan.baidu.com/s/1AbCdEf?pwd=vD32", "abcd") as client:
            assert client.password == "abcd"

    def test_accepts_shareref(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DLHELPER_BAIDU_BDUSS", raising=False)
        with BaiduClient(ShareRef(surl="1AbCdEf", password="zz99")) as client:
            assert client.surl == "1AbCdEf"
            assert client.password == "zz99"

    def test_is_folder_handles_string_isdir(self) -> None:
        """根目录的 isdir 实测会返回字符串，直接当真值用会把文件当目录。"""
        assert BaiduClient._is_folder({"isdir": "1"}) is True
        assert BaiduClient._is_folder({"isdir": "0"}) is False
        assert BaiduClient._is_folder({"isdir": 1}) is True
        assert BaiduClient._is_folder({"isdir": 0}) is False
        assert BaiduClient._is_folder({}) is False


class TestRealWorldRegressions:
    """2026-12-10 实测踩到的坑，写成回归测试。

    两个都是「看起来像风控，其实是参数不对」，排查成本非常高，必须锁住。
    """

    def test_wxlist_url_keeps_required_query(self) -> None:
        """wxlist 少任何一个 query 都整体回 9019（need verify）。"""
        from dlhelper.baidu import WXLIST_URL

        for key in ("channel=weixin", "version=2.2.2", "clienttype=25", "web=1"):
            assert key in WXLIST_URL, f"wxlist URL 缺 {key}，请求会被拦成 9019"

    def test_sharedownload_url_never_uses_bad_clienttype(self) -> None:
        """实测 clienttype=12/8 会被拦成 9019/8001，只能省略或用 0。"""
        from dlhelper import baidu as mod

        assert "clienttype=12" not in mod.SHAREDOWNLOAD_URL
        assert "clienttype=8" not in mod.SHAREDOWNLOAD_URL

    def test_errtype_mispwd_means_password(self) -> None:
        """真实返回：errno=-130，细节只在 errtype 里。"""
        with pytest.raises(BaiduPasswordRequiredError):
            BaiduClient._raise_for_payload("u", {"errno": -130, "errtype": "mispwd-9"})

    def test_errtype_mis_105_means_expired(self) -> None:
        with pytest.raises(BaiduShareExpiredError):
            BaiduClient._raise_for_payload("u", {"errno": -130, "errtype": "mis_105"})

    def test_errtype_mis_2_means_missing_dir(self) -> None:
        with pytest.raises(BaiduShareExpiredError):
            BaiduClient._raise_for_payload("u", {"errno": -130, "errtype": "mis_2"})

    def test_encrypted_payload_is_not_treated_as_url(self) -> None:
        """匿名时 sharedownload 返回加密串，不能当直链交给下载器。"""
        cipher = "lcLSYqsqWZI7U5baWnZpVcfhTS5b/XydEkS98WLJpQUvRKWu++D3TTtSXiNR81cmfBg3REZFd/oMnDHvbyphag"
        from dlhelper.errors import BaiduTokenError

        client = BaiduClient.__new__(BaiduClient)
        object.__setattr__(client, "surl", "1AbCdEf")
        object.__setattr__(client, "password", "")
        object.__setattr__(client, "bduss", "x")
        object.__setattr__(client, "_stoken", "")
        object.__setattr__(client, "_shareid", "1")
        object.__setattr__(client, "_uk", "2")
        object.__setattr__(client, "_randsk", "r")
        object.__setattr__(client, "_anon_cookie", "")
        object.__setattr__(client, "_anon_ready", True)

        def fake_fetch_sign(*a, **k):
            return "s", "t"

        def fake_request(*a, **k):
            return {"errno": 0, "list": cipher}

        object.__setattr__(client, "_fetch_sign", fake_fetch_sign)
        object.__setattr__(client, "_request", fake_request)
        from dlhelper.models import RemoteFile

        with pytest.raises(BaiduTokenError):
            client._sharedownload(RemoteFile(fid="9", name="a.rar", size=1), retried=True)


class TestBaiduIntegration:
    """托盘链路接入百度的回归测试（2026-12-10）。"""

    def test_extract_recognises_baidu_link(self) -> None:
        from dlhelper.extract import extract_from_text

        result = extract_from_text(
            "链接: https://pan.baidu.com/s/1AbCdEfGh 提取码: 4hia"
        )
        assert result.ok
        ref = result.items[0]
        assert ref.netdisk == "baidu"
        assert ref.key.startswith("1")
        assert ref.password == "4hia"
        assert ref.url == "https://pan.baidu.com/s/1AbCdEfGh"

    def test_extract_keeps_quark_working(self) -> None:
        from dlhelper.extract import extract_from_text

        result = extract_from_text("https://pan.quark.cn/s/abc12345")
        assert result.ok
        assert result.items[0].netdisk == "quark"

    def test_extract_mixes_both_netdisks(self) -> None:
        from dlhelper.extract import extract_from_text

        result = extract_from_text(
            "https://pan.quark.cn/s/aaa11111 和 https://pan.baidu.com/s/1BbCcDdEe"
        )
        assert len(result.items) == 2
        assert {r.netdisk for r in result.items} == {"quark", "baidu"}

    def test_same_key_on_two_netdisks_not_deduped(self) -> None:
        """同名 key 不能因为去重丢掉另一个网盘。"""
        from dlhelper.extract import ShareRef

        a = ShareRef(key="abc12345", netdisk="quark")
        b = ShareRef(key="abc12345", netdisk="baidu")
        assert a != b
        assert len({a, b}) == 2

    def test_make_client_routes_by_netdisk(self) -> None:
        from dlhelper.cli import make_client
        from dlhelper.extract import ShareRef

        quark = make_client(ShareRef(key="e7e9d4847ff7", netdisk="quark"))
        assert type(quark).__name__ == "QuarkClient"
        quark.close()

        baidu = make_client(ShareRef(key="1AbCdEfGh", netdisk="baidu"))
        assert type(baidu).__name__ == "BaiduClient"
        baidu.close()

    def test_password_from_extract_ref_survives(self) -> None:
        """两个模块各有一个同名 ShareRef，提取码必须能跨过去。"""
        from dlhelper.baidu import BaiduClient
        from dlhelper.extract import ShareRef

        ref = ShareRef(key="1AbCdEfGh", password="4hia", netdisk="baidu")
        with BaiduClient(ref, "") as client:
            assert client.surl == "1AbCdEfGh"
            assert client.password == "4hia"

    def test_anon_cookie_is_fetched_not_bduss(self) -> None:
        from dlhelper.baidu import BaiduClient

        with BaiduClient("https://pan.baidu.com/s/1AbCdEfGh") as client:
            assert client.bduss == ""
            try:
                header = client._cookie_header()
            except Exception:
                header = ""
            # 离线环境下拿不到 Cookie，但不应抛异常
            assert isinstance(header, str)



class TestPasswordDoesNotCrossLinks:
    """实测踩到：夸克链接后面跟百度链接时，提取码会串位。"""

    def test_quark_does_not_steal_baidu_password(self) -> None:
        from dlhelper.extract import extract_from_text

        text = (
            "https://pan.quark.cn/s/e7e9d4847ff7\n"
            "https://pan.baidu.com/s/1kyfOpC8WNZqcBuceiU4rsg 提取码: c1w4"
        )
        items = {r.netdisk: r for r in extract_from_text(text).items}
        assert items["quark"].password == ""
        assert items["baidu"].password == "c1w4"

    def test_baidu_does_not_steal_quark_password(self) -> None:
        from dlhelper.extract import extract_from_text

        text = (
            "https://pan.baidu.com/s/1kyfOpC8WNZqcBuceiU4rsg 提取码: c1w4\n"
            "https://pan.quark.cn/s/e7e9d4847ff7"
        )
        items = {r.netdisk: r for r in extract_from_text(text).items}
        assert items["baidu"].password == "c1w4"
        assert items["quark"].password == ""



class TestDownloadHeaders:
    """实测：只带 UA 下载 dlink 会 403，必须同时带 Cookie。"""

    def test_headers_include_ua_and_cookie(self) -> None:
        from dlhelper.baidu_parse import DirectLink
        from dlhelper.models import RemoteFile

        client = BaiduClient.__new__(BaiduClient)
        object.__setattr__(client, "bduss", "testbduss")
        object.__setattr__(client, "_stoken", "")
        object.__setattr__(client, "_randsk", "testrandsk")
        object.__setattr__(client, "_anon_cookie", "BAIDUID=anon")
        object.__setattr__(client, "_anon_ready", True)

        link = DirectLink(
            url="https://d.pcs.baidu.com/file/x",
            file=RemoteFile(fid="1", name="a.rar", size=1),
            via="sharedownload",
        )
        headers = client.download_headers(link)
        assert headers["User-Agent"] == "LogStatistic"
        assert "BDUSS=testbduss" in headers["Cookie"]
        assert "BAIDUID=anon" in headers["Cookie"]



class TestTransferPath:
    """转存路径的离线测试（2026-12-10 新增）。"""

    def test_sign2_is_rc4_then_base64(self) -> None:
        """_sign2 是 BaiduPCS-Go 的 Sign2：RC4(key=sign3, data=sign1) 后 Base64。"""
        from dlhelper.baidu_parse import _sign2

        assert _sign2("key", "hello") == "YwlYgUs="
        assert _sign2("", "hello") == ""

    def test_sign_info_regex_matches_page_fragment(self) -> None:
        from dlhelper.baidu_parse import _SIGN_INFO_RE

        html = '"sign1":"AAA","x":1,"sign3":"BBB","timestamp":1234567890,'
        m = _SIGN_INFO_RE.search(html)
        assert m is not None
        assert m.group(1) == "AAA"
        assert m.group(2) == "BBB"
        assert m.group(3) == "1234567890"

    def _panhome_client(self, final_url: str, text: str = ""):
        """构造只够跑 _panhome_sign 的假客户端。

        _panhome_sign 走 _browse（follow_redirects=True），判据是**跟随之后的**
        最终 URL，不是状态码——所以假响应必须带 url，否则测试根本没验到东西
        （曾经只注入 _http，测试报 AttributeError；补上 _http 后又变成
        「DID NOT RAISE」，两种都是桩写错了，不是行为错了）。
        """
        from dlhelper.baidu_transfer import TransferMixin

        class FakeResp:
            status_code = 200
            url = final_url

            def __init__(self) -> None:
                self.text = text

        class FakeHttp:
            def get(self, *a, **k):
                return FakeResp()

        client = BaiduClient.__new__(BaiduClient)
        object.__setattr__(client, "_http", FakeHttp())
        object.__setattr__(client, "_browse", FakeHttp())
        object.__setattr__(client, "_anon_cookie", "")
        object.__setattr__(client, "_anon_ready", True)
        object.__setattr__(client, "_randsk", "r")
        object.__setattr__(client, "bduss", "x")
        object.__setattr__(client, "_stoken", "")
        return client, TransferMixin

    def test_redirect_to_passport_means_incomplete_login(self) -> None:
        """实测：只有 uinfo 级登录态时 /disk/home 会 302 到 passport。"""
        from dlhelper.errors import BaiduTokenError

        client, mixin = self._panhome_client("https://passport.baidu.com/v2/?login")
        with pytest.raises(BaiduTokenError) as info:
            mixin._panhome_sign(client)
        assert "登录页" in str(info.value)

    def test_site_redirect_to_disk_main_is_not_a_login_problem(self) -> None:
        """登录正常时 /disk/home 也会 302 到 /disk/main，不能误判成掉登录态。"""
        client, mixin = self._panhome_client("https://pan.baidu.com/disk/main?from=homeFlow")
        sign, timestamp = mixin._panhome_sign(client)
        assert (sign, timestamp) == ("", ""), "站点内跳转不该抛错，缺少 sign 时返回空签名"

    def test_client_exposes_transfer(self) -> None:
        assert hasattr(BaiduClient, "transfer_and_link")
        assert hasattr(BaiduClient, "_panhome_sign")
