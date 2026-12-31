"""回归：百度转存链路的三个真实坑（2026-12-10 实测踩出）。

都来自用真实 BDUSS+STOKEN 跑通大文件下载的过程：

1. /disk/home 登录正常时也会 302 到 /disk/main?from=homeFlow，这是站内跳转。
   旧代码只看 status_code == 302 就抛「没登录」，把整条转存路径挡死。
2. 302 的响应体是空的，sign1/sign3 在跳转后的页面里，必须跟随跳转。
   新版页面可能已经没有 sign，此时不带 sign 也能转存。
3. errno=2 message=文件已存在 不是失败：之前转存过同一文件就会这么回。
   _request 会在 errno!=0 时先抛异常，所以必须在调用处捕获。
"""

from __future__ import annotations

import json
import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))

import pytest  # noqa: E402

from dlhelper.baidu_transfer import TransferMixin  # noqa: E402
from dlhelper.errors import BaiduApiError, BaiduTokenError  # noqa: E402


class _Resp:
    def __init__(self, status_code=200, text="", url="https://pan.baidu.com/disk/main", location=""):
        self.status_code = status_code
        self.text = text
        self.url = url
        self.headers = {"location": location} if location else {}


class _Brow:
    """假的「跟随跳转」客户端：get() 直接返回预设页面。"""

    def __init__(self, page):
        self.page = page

    def get(self, url, headers=None):
        return self.page


class _Fake:
    """够用的假客户端：只实现被调用的部分。"""

    def __init__(self, transfer_exc=None, dlink="https://d.pcs.baidu.com/x"):
        self.transfer_exc = transfer_exc
        self.dlink = dlink
        self.requests: list[dict] = []

    def _request(self, method, url, **kwargs):
        self.requests.append(
            {
                "method": method,
                "url": str(url),
                "params": kwargs.get("params"),
                "data": kwargs.get("data"),
            }
        )
        if self.transfer_exc is not None and "transfer" in str(url):
            raise self.transfer_exc
        if "transfer" in str(url):
            return {"errno": 0, "extra": {"list": [{"to": "/转存目标.rar"}]}}
        return {"errno": 0, "info": [{"errno": 0, "dlink": self.dlink}]}


class _Client(TransferMixin):
    """把假响应接到 mixin 需要的属性上。"""

    def __init__(self, fake, sign_page=None):
        self._fake = fake
        self._shareid = "123"
        self._uk = "456"
        self._randsk = "randsk"
        self.surl = "abc"
        self._stoken = "stoken"
        # 真代码里 _browse 是 httpx.Client（属性，不是方法），这里也必须是属性，
        # 否则 _browse.get() 会炸在 "function object has no attribute 'get'"
        self._browse = _Brow(sign_page or _Resp())

    def _cookie_header(self):
        return "BDUSS=x"

    def _request(self, *a, **k):
        return self._fake._request(*a, **k)

    def _require_login(self):
        return None

    def _bdstoken(self):
        return "BDS"


class TestPanhome302IsNotLoginFailure:
    def test_station_redirect_is_accepted(self):
        """302 到 /disk/main 是站内跳转，不能判成掉登录态。

        这里必须真的构造一个 status_code=302 的响应：假响应若直接是 200，
        测试根本走不到那个分支，旧 bug 放回去也不会失败（实测过）。
        """
        page = _Resp(
            302,
            text='x "sign1":"S1" y "sign3":"S3","timestamp":12345,',
            url="https://pan.baidu.com/disk/main?from=homeFlow",
            location="/disk/main?from=homeFlow",
        )
        c = _Client(_Fake(), sign_page=page)
        sign, ts = c._panhome_sign()
        assert ts == "12345", "站内 302 被误判成没登录了"
        assert sign, "应该算出签名"

    def test_passport_location_on_302_fails(self):
        """302 且 location 指向 passport 时，必须报掉登录态。"""
        page = _Resp(
            302,
            url="https://pan.baidu.com/disk/home",
            location="https://passport.baidu.com/v2/?login",
        )
        c = _Client(_Fake(), sign_page=page)
        with pytest.raises(BaiduTokenError):
            c._panhome_sign()

    def test_passport_redirect_still_fails(self):
        """真掉登录态（跳 passport）仍然要报错。"""
        page = _Resp(200, url="https://passport.baidu.com/v2/?login")
        c = _Client(_Fake(), sign_page=page)
        with pytest.raises(BaiduTokenError):
            c._panhome_sign()

    def test_missing_sign_is_not_an_error(self):
        """新版页面没有 sign1/sign3 时返回空签名，不报「登录态不完整」。"""
        page = _Resp(200, text="<html>no sign here</html>")
        c = _Client(_Fake(), sign_page=page)
        sign, ts = c._panhome_sign()
        assert (sign, ts) == ("", ""), "取不到 sign 应该是空签名，不是抛错"


class TestFileExistsIsNotFailure:
    def _file(self):
        from dlhelper.models import RemoteFile

        return RemoteFile(name="星际.rar", size=165851472, fid="727", fid_token="")

    def test_existing_file_still_yields_link(self):
        """「文件已存在」时要继续取链，不能让用户手工处理。"""
        fake = _Fake(
            transfer_exc=BaiduApiError("https://pan.baidu.com/share/transfer", 2, "文件已存在")
        )
        c = _Client(fake)
        link = c.transfer_and_link(self._file())
        assert link.url == "https://d.pcs.baidu.com/x", "文件已存在时应该从网盘取链"

        meta = [r for r in fake.requests if "filemetas" in r["url"]]
        assert meta, "没有发出 filemetas 请求"
        target = (meta[0]["data"] or {}).get("target") or (meta[0]["params"] or {}).get("target")
        assert json.loads(target) == ["/星际.rar"], f"路径拼错了：{target}"

    def test_other_transfer_error_still_raises(self):
        """别的错误不能被吞掉。"""
        fake = _Fake(
            transfer_exc=BaiduApiError("https://pan.baidu.com/share/transfer", 2, "转存路径错误")
        )
        c = _Client(fake)
        with pytest.raises(BaiduApiError):
            c.transfer_and_link(self._file())
