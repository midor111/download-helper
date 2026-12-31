from __future__ import annotations
import json
import httpx
from dlhelper.baidu_parse import _SIGN_INFO_RE, _sign2
from dlhelper.errors import BaiduApiError, BaiduTokenError
from dlhelper.models import RemoteFile
def _json_list(value: str) -> str:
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
        try:
            response = self._http.request(
                "HEAD",
                dlink,
                headers={"User-Agent": LOG_UA, "Cookie": self._cookie_header()},
            )
        except httpx.HTTPError:
            return ""
        return (response.headers.get("location") or "").replace("https://", "http://", 1)
    def _panhome_sign(self) -> tuple[str, str]:
        response = self._browse.get(
            PANHOME_URL,
            headers={"User-Agent": PANHOME_UA, "Cookie": self._cookie_header()},
        )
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
    def transfer_and_link(self, file: RemoteFile, *, target_dir: str = "/"):
        from dlhelper.baidu_parse import DirectLink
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
        attempts = (
            (
                "POST",
                {"dlink": "1", "web": "1", "app_id": "250528", "bdstoken": bdstoken},
                {"target": _json_list(path)},
            ),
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
