"""UC 网盘 Provider。

实测依据（2026-12-11 抓源码核对，见 docs/decisions-netdisks.md）：
- token : POST /share/sharepage/token   {share_for_transfer, pwd_id, passcode}
- detail: GET  /transfer_share/detail   pwd_id + passcode + stoken
- link  : POST /file/download           fids + fids_token + stoken

UC 与夸克接口同源（都是 clouddrive），差别在三处：
1. 域名 `pc-api.uc.cn`（夸克是 `drive-pc.quark.cn`）
2. `pr` 参数是 `UCBrowser`（夸克是 `ucpro`）
3. **UC 用 `transfer_share/detail` 而不是 `sharepage/detail`**，且必须带 passcode

下载直链需要同会话 Cookie（`__puus`），所以这里如实带回 session_token。
"""

from __future__ import annotations

import time

import httpx

from ...core.errors import NetworkError, PasswordRequiredError, ShareExpiredError
from ...core.models import FileTree, RemoteFile, ShareInfo

API = "https://pc-api.uc.cn/1/clouddrive"
TOKEN_URL = API + "/share/sharepage/token"
DETAIL_URL = API + "/transfer_share/detail"
DOWNLOAD_URL = API + "/file/download"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 "
    "Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch"
)
H5_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

HEADERS = {
    "User-Agent": UA,
    "Content-Type": "application/json;charset=UTF-8",
    "Referer": "https://drive.uc.cn/",
    "Origin": "https://drive.uc.cn",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}
H5_HEADERS = {
    "User-Agent": H5_UA,
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://drive.uc.cn/",
    "Origin": "https://drive.uc.cn",
}

PAGE_SIZE = 100
MAX_PAGES = 200
MAX_DEPTH = 12
MAX_RETRIES = 3
RETRY_BACKOFF = 0.8

#: 预览签发接口与夸克同形，只是换域名。免鉴权的 dl-c-* 直链从这里来，
#: 比走 file/download 稳定（后者要 Cookie 且会过期）。
PREVIEW_URL = "https://pc-api.uc.cn/1/clouddrive/share/sharepage/rich_text/preview"


def _share_key(url: str) -> str:
    """从 `https://drive.uc.cn/s/XXXX` / `https://fast.uc.cn/s/XXXX` 取 key。"""
    text = (url or "").strip()
    if "/s/" in text:
        text = text.split("/s/", 1)[1]
    else:
        text = text.rstrip("/").rsplit("/", 1)[-1]
    for sep in ("?", "#", "&"):
        text = text.split(sep)[0]
    if not text:
        raise ValueError("无法从链接中解析出分享 ID")
    return text.strip()


class UCProvider:
    """UC 网盘的 Provider 实现。"""

    name = "uc"

    def __init__(self, url: str, password: str = "", *, timeout: float = 30.0) -> None:
        self.share_key = _share_key(url)
        self.password = (password or "").strip()
        self.timeout = timeout
        self._stoken = ""
        self._info = ShareInfo(share_key=self.share_key, share_url=url)
        self._pc = httpx.Client(headers=HEADERS, timeout=timeout, follow_redirects=True)
        self._h5 = httpx.Client(headers=H5_HEADERS, timeout=timeout, follow_redirects=True)

    # ---- 生命周期 ----

    def open(self) -> None:
        if not self._stoken:
            self._fetch_token()

    def __enter__(self) -> "UCProvider":
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        for client in (self._pc, self._h5):
            try:
                client.close()
            except Exception:
                pass

    # ---- 底层 ----

    def _request(
        self,
        method: str,
        url: str,
        *,
        client: httpx.Client | None = None,
        **kwargs: object,
    ) -> dict:
        client = client or self._pc
        last: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                response = client.request(method, url, **kwargs)  # type: ignore[arg-type]
            except httpx.HTTPError as exc:
                last = NetworkError(f"{url} 请求失败：{exc}")
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue

            if response.status_code >= 500:
                last = NetworkError(f"{url} 服务端错误 HTTP {response.status_code}")
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue

            try:
                payload = response.json()
            except ValueError:
                last = NetworkError(f"{url} 返回非 JSON（HTTP {response.status_code}）")
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue

            self._raise_for_payload(payload)
            return payload
        raise last or NetworkError(f"{url} 请求失败")

    @staticmethod
    def _raise_for_payload(payload: dict) -> None:
        code = payload.get("code")
        message = payload.get("message") or ""
        if code in (0, None):
            return
        if "提取码" in message or "passcode" in message.lower():
            raise PasswordRequiredError(f"需要提取码或提取码错误：{message}")
        if "分享已失效" in message or "不存在" in message or code in (41004, 41006):
            raise ShareExpiredError(f"分享已失效：{message or code}")
        raise NetworkError(f"UC 接口返回 code={code}：{message}")

    def _fetch_token(self) -> str:
        payload = self._request(
            "POST",
            TOKEN_URL,
            params={"entry": "ft", "fr": "pc", "pr": "UCBrowser"},
            json={
                "share_for_transfer": True,
                "pwd_id": self.share_key,
                "passcode": self.password,
            },
        )
        data = payload.get("data") or {}
        stoken = data.get("stoken") or ""
        if not stoken:
            raise ShareExpiredError("拿不到 stoken：分享可能已失效，或需要提取码")
        self._stoken = stoken
        self._info.title = data.get("title") or self._info.title
        return stoken

    # ---- 文件树 ----

    def list_files(self, *, max_depth: int = MAX_DEPTH) -> FileTree:
        self.open()
        tree = FileTree(info=self._info)
        seen: set[str] = set()

        def walk(pdir_fid: str, path: tuple[str, ...], depth: int) -> None:
            if depth > max_depth:
                return
            tree.folders_scanned += 1
            for item in self._list_dir(pdir_fid):
                fid = item.get("fid") or ""
                name = item.get("file_name") or ""
                if not fid:
                    continue
                if not item.get("file", True):
                    if fid in seen:
                        continue
                    seen.add(fid)
                    walk(fid, path + (name,), depth + 1)
                else:
                    tree.files.append(
                        RemoteFile(
                            fid=fid,
                            name=name,
                            size=int(item.get("size") or 0),
                            fid_token=item.get("share_fid_token") or "",
                            path=path,
                            updated_at=int(item.get("updated_at") or 0),
                        )
                    )

        walk("0", (), 0)
        self._info.file_num = len(tree.files)
        tree.info = self._info
        return tree

    def _list_dir(self, pdir_fid: str):
        """逐页产出目录项。空列表即结束。"""
        for page in range(1, MAX_PAGES + 1):
            payload = self._request(
                "GET",
                DETAIL_URL,
                params={
                    "pwd_id": self.share_key,
                    "passcode": self.password,
                    "stoken": self._stoken,
                    "pdir_fid": pdir_fid or "0",
                    "_page": page,
                    "_size": PAGE_SIZE,
                    "_fetch_total": 1,
                    "entry": "ft",
                    "fr": "pc",
                    "pr": "UCBrowser",
                },
            )
            tree_pages = payload.get("metadata") or {}
            items = (payload.get("data") or {}).get("list") or []
            if page == 1:
                tree_pages = tree_pages or {}
            if not items:
                return
            for item in items:
                yield item
            if len(items) < PAGE_SIZE:
                return
            total = int(tree_pages.get("_total") or 0)
            if total and page * PAGE_SIZE >= total:
                return

    # ---- 直链 ----

    def get_direct_link(self, file: RemoteFile):
        """先走 H5 预览（免鉴权公开地址），失败退回 file/download。"""
        from ...quark import DirectLink

        self.open()
        try:
            url = self._preview_link(file)
            return DirectLink(url=url, file=file, via="preview", expires_in=0)
        except Exception:
            pass

        body: dict = {
            "fids": [file.fid],
            "pwd_id": self.share_key,
            "stoken": self._stoken,
        }
        if file.fid_token:
            body["fids_token"] = [file.fid_token]
        payload = self._request(
            "POST",
            DOWNLOAD_URL,
            params={"entry": "ft", "fr": "pc", "pr": "UCBrowser"},
            json=body,
        )
        data = payload.get("data")
        if isinstance(data, list) and data:
            url = (data[0] or {}).get("download_url") or ""
            if url:
                return DirectLink(url=url, file=file, via="download", expires_in=0)
        raise NetworkError(f"未能获取直链：{file.name}")

    def _preview_link(self, file: RemoteFile) -> str:
        payload = self._request(
            "GET",
            PREVIEW_URL,
            client=self._h5,
            params={
                "fid": file.fid,
                "fid_token": file.fid_token,
                "fr": "h5",
                "pr": "UCBrowser",
                "pwd_id": self.share_key,
                "stoken": self._stoken,
            },
        )
        url = (payload.get("data") or {}).get("download_url") or ""
        if not url:
            raise NetworkError(f"H5 预览未签发地址：{file.name}")
        return url

    def download_headers(self, link) -> dict[str, str]:
        """公开 CDN（dl-c-*）不需要头；访客直链要带同会话 Cookie。"""
        url = getattr(link, "url", "") or ""
        host = url.split("/")[2] if "//" in url else ""
        if host.startswith("dl-c-"):
            return {}
        cookies = []
        for client in (self._pc, self._h5):
            for cookie in client.cookies.jar:
                if cookie.name in ("__puus", "__pus", "__sdid"):
                    cookies.append(f"{cookie.name}={cookie.value}")
        if not cookies:
            return {}
        return {"Cookie": "; ".join(dict.fromkeys(cookies))}

    @property
    def session_token(self) -> str:
        return self._stoken

    def adopt_session(self, token: str) -> None:
        if token:
            self._stoken = token
