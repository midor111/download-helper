"""百度网盘「转存」路径：大文件唯一可行的取链方式。

为什么单独成文件：
- 分享接口 sharedownload 对约 50MB 以上的文件只回 AES 加密串，不签发直链，
  与是否登录无关（2026-12-10 实测）。绕法只有「转存到自己网盘再取链」。
- 这段逻辑来自 BaiduPCS-Go 的实测实现，签名算法在 baidu_parse._sign2。

前置条件：BDUSS 必须是**完整网页登录态**。
仅能通过 xpan uinfo 校验的 BDUSS 在 /disk/home 会被 302 到 passport 登录页，
此时抛 BaiduTokenError 并说明缺什么，不静默失败。
"""

from __future__ import annotations

import json

import httpx

from .baidu_parse import _SIGN_INFO_RE, _sign2
from .errors import BaiduApiError, BaiduTokenError
from .models import RemoteFile


def _json_list(value: str) -> str:
    """把单个路径/ID 包成 JSON 数组字符串。

    用 json.dumps 而不是手拼 f'["{path}"]'：
    文件名里出现引号、反斜杠或中文时，手拼会产生非法 JSON，
    服务端直接解析失败（看起来像路径不对，实际是转义错了）。
    """
    return json.dumps([value], ensure_ascii=False)

TRANSFER_URL = "https://pan.baidu.com/share/transfer"
BDSTOKEN_URL = (
    "https://pan.baidu.com/api/gettemplatevariable"
    "?clienttype=0&app_id=250528&web=1&fields=[%22bdstoken%22]"
)
FILEMETAS_URL = "https://pan.baidu.com/api/filemetas"
PANHOME_URL = "https://pan.baidu.com/disk/home"
PANHOME_UA = "Mozilla/5.0"
LOG_UA = "LogStatistic"


class TransferMixin:
    """给 BaiduClient 提供转存能力（mixin 避免单文件超 20KB）。"""

    # 由 BaiduClient 提供
    _http: httpx.Client
    _shareid: str
    _uk: str
    _randsk: str
    surl: str
    bduss: str

    def _cookie_header(self) -> str:  # pragma: no cover - 由宿主实现
        raise NotImplementedError

    def _request(self, *args: object, **kwargs: object) -> dict:  # pragma: no cover
        raise NotImplementedError

    def _require_login(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def list_files(self):  # pragma: no cover
        raise NotImplementedError

    def _resolve_real_link(self, dlink: str) -> str:
        """HEAD dlink 取 302 的 Location，即可直接交给下载器的地址。"""
        try:
            response = self._http.request(
                "HEAD",
                dlink,
                headers={"User-Agent": LOG_UA, "Cookie": self._cookie_header()},
            )
        except httpx.HTTPError:
            return ""
        return (response.headers.get("location") or "").replace("https://", "http://", 1)

    # ---------- 签名与 token ----------

    def _panhome_sign(self) -> tuple[str, str]:
        """从网盘首页抽 sign1/sign3/timestamp 并算出签名。

        两个实测坑（2026-12-10，真实 BDUSS+STOKEN）：
        1. 登录正常时 /disk/home 也会 **302 到 /disk/main?from=homeFlow**（站内跳转）。
           只看状态码会把「登录正常」误判成「没登录」，把整条转存路径挡死。
        2. 302 的响应体是空的，sign 在跳转后的页面里。所以必须跟随跳转，
           且用 `_browse`（follow_redirects=True）而不是 `_http`。

        sign 在新版页面里可能已经不存在（百度改版频繁）。取不到时返回空签名，
        由调用方按「不带 sign」的方式请求——实测转存本身并不强制要 sign。
        """
        response = self._browse.get(
            PANHOME_URL,
            headers={"User-Agent": PANHOME_UA, "Cookie": self._cookie_header()},
        )
        # 掉登录态有两种表现，都要认：
        #   1) 跟随后最终 URL 落在 passport（正常情况）
        #   2) 客户端没跟随跳转时，302 的 location 指向 passport（要单独查）
        # 只看 final_url 会漏掉第 2 种，表现为「以为登录正常，其实早就掉了」。
        final_url = str(getattr(response, "url", ""))
        location = ""
        headers = getattr(response, "headers", None) or {}
        try:
            location = str(headers.get("location") or "")
        except Exception:
            location = ""
        if any(
            marker in url.lower()
            for url in (final_url, location)
            for marker in ("passport", "login")
        ):
            raise BaiduTokenError(
                "转存需要完整登录态：网盘首页跳转到了登录页。"
                "请同时提供 BDUSS 与 STOKEN（浏览器登录 pan.baidu.com 后两者都有）。"
            )

        match = _SIGN_INFO_RE.search(response.text or "")
        if not match:
            # 新版页面没有 sign1/sign3，不是登录问题，别报成掉登录态
            return "", ""
        sign1, sign3, timestamp = match.group(1), match.group(2), match.group(3)
        return _sign2(sign3, sign1), timestamp

    def _bdstoken(self) -> str:
        payload = self._request(
            "GET",
            BDSTOKEN_URL,
            headers={"User-Agent": PANHOME_UA, "Cookie": self._cookie_header()},
        )
        result = payload.get("result")
        token = str(result.get("bdstoken") or "") if isinstance(result, dict) else ""
        if not token:
            raise BaiduTokenError("取不到 bdstoken，转存不可用（登录态不完整）。")
        return token

    # ---------- 转存主流程 ----------

    def transfer_and_link(self, file: RemoteFile, *, target_dir: str = "/"):
        """转存到自己网盘，再从网盘取链。"""
        from .baidu_parse import DirectLink

        self._require_login()
        if not self._randsk:
            self.list_files()

        sign, timestamp = self._panhome_sign()
        bdstoken = self._bdstoken()
        randsk = file.fid_token or self._randsk

        params = {
            "shareid": self._shareid,
            "from": self._uk,
            "sekey": randsk,
            "channel": "chunlei",
            "web": "1",
            "app_id": "250528",
            "clienttype": "0",
            "bdstoken": bdstoken,
        }
        # 新版页面没有 sign1/sign3 时不要带空参：空字符串会被服务端当成
        # 「带了但不合法」，反而不如不带（实测不带 sign 也能转存成功）。
        if sign and timestamp:
            params["sign"] = sign
            params["timestamp"] = timestamp

        target_path = ""
        try:
            payload = self._request(
                "POST",
                TRANSFER_URL,
                params=params,
                headers={
                    "User-Agent": PANHOME_UA,
                    "Cookie": self._cookie_header(),
                    "Referer": f"https://pan.baidu.com/s/{self.surl}",
                },
                data={"fsidlist": f"[{file.fid}]", "path": target_dir},
            )
        except BaiduApiError as exc:
            # 「文件已存在」不是失败：之前转存过同一个文件时百度会这么回
            # （errno=2 message=文件已存在）。文件就在网盘根目录，
            # 直接用原文件名拼路径取链即可。
            # _request 内部会在 errno!=0 时先抛异常，所以这里必须捕获，
            # 不能等 payload 回来再判断（实测走到不那段代码）。
            text = str(exc)
            if "已存在" in text or "exist" in text.lower():
                target_path = "/" + file.name
            else:
                raise
        else:
            extra = payload.get("extra")
            if isinstance(extra, dict):
                items = extra.get("list") or []
                if items and isinstance(items[0], dict):
                    target_path = str(items[0].get("to") or "")

        if not target_path:
            raise BaiduApiError(
                TRANSFER_URL,
                None,
                f"转存失败：既没拿到目标路径，也不是「文件已存在」（{file.name}）",
            )

        url = self._file_dlink_by_path(target_path, bdstoken)
        return DirectLink(url=url, file=file, via="transfer", expires_in=8 * 3600)

    def _file_dlink_by_path(self, path: str, bdstoken: str) -> str:
        """转存后从自己网盘取直链。

        参数形态是踩过的坑（见 docs/decisions-baidu.md F48）：
        `/api/filemetas` 上 `target` 要的是**路径数组**（且必须 POST 放 body），
        `fsids` 要的才是 **fs_id 数组**（GET query）。
        当时把 fs_id 递给 target 当 GET query 用，服务端拿它当路径查不到文件，
        回 `31021`（官方定义是 network error）与 `31066`（file does not exist），
        被误读成「非会员不让下」——不是，是参数错了。

        这里按正确形态依次尝试，第一个拿到 dlink 的就返回。
        """
        attempts = (
            # 形态 A：POST + body，target 是路径（iScript pan.baidu.com.py:1549）
            (
                "POST",
                {"dlink": "1", "web": "1", "app_id": "250528", "bdstoken": bdstoken},
                {"target": _json_list(path)},
            ),
            # 形态 B：GET + query，target 是路径（保持兼容，部分客户端这么用）
            (
                "GET",
                {
                    "target": _json_list(path),
                    "dlink": "1",
                    "web": "1",
                    "app_id": "250528",
                    "bdstoken": bdstoken,
                },
                None,
            ),
        )

        last_error = ""
        for method, params, data in attempts:
            try:
                payload = self._request(
                    method,
                    FILEMETAS_URL,
                    params=params,
                    data=data,
                    headers={"User-Agent": PANHOME_UA, "Cookie": self._cookie_header()},
                )
            except BaiduApiError as exc:
                last_error = str(exc)
                continue

            infos = payload.get("info") or []
            if infos and isinstance(infos[0], dict):
                dlink = str(infos[0].get("dlink") or "")
                if dlink:
                    return dlink
                inner = infos[0].get("errno")
                last_error = f"info[0].errno={inner}"
            else:
                last_error = f"errno={payload.get('errno')}"

        raise BaiduApiError(
            FILEMETAS_URL,
            None,
            f"转存后取不到 dlink（{last_error}）。"
            "31021/31066 通常是参数形态或路径不对，不是会员限制",
        )
