"""夸克网盘分享解析客户端。

实测依据见 docs/decisions-download-helper.md 的 F11~F19：
- token    : POST /share/sharepage/token      拿 stoken（提取码在 passcode 字段）
- detail   : GET  /share/sharepage/detail     列目录，_size 上限 100，空列表即结束
- download : POST /file/download              小文件直链；>10MiB 返回 23018
- preview  : GET  /share/sharepage/rich_text/preview (fr=h5)
             对任意大小文件按 fid 签发 dl-c-* 公开直链，免鉴权，有效期约 21 小时

为降低复杂度，取直链默认走 preview，失败再退回 download。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Iterator

import httpx

from .errors import (
    CODE_SIZE_LIMIT,
    CODE_VIOLATION,
    ContentLimitError,
    NetworkError,
    PasswordRequiredError,
    PreviewUnavailableError,
    QuarkApiError,
    ShareBlockedError,
    ShareExpiredError,
)
from .models import FileTree, RemoteFile, ShareInfo

TOKEN_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
DOWNLOAD_URL = "https://drive-pc.quark.cn/1/clouddrive/file/download"
PREVIEW_URL = "https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview"

# 夸克 PC 端 UA：token / detail / download 三个接口要求
PC_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 "
    "Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch"
)
# H5 预览必须用浏览器 UA 与 vt.quark.cn 的 Referer，用 PC 头会失败（F13）
H5_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

PC_HEADERS = {
    "User-Agent": PC_UA,
    "Content-Type": "application/json;charset=UTF-8",
    "Referer": "https://pan.quark.cn/",
    "Origin": "https://pan.quark.cn",
    "Accept": "application/json, text/plain, */*",
}
H5_HEADERS = {
    "User-Agent": H5_UA,
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://vt.quark.cn/",
    "Origin": "https://vt.quark.cn",
    "x-clouddrive-st": "null",
}

PAGE_SIZE = 100          # 实测上限，再大也只返回 100
MAX_PAGES = 200          # 单层目录最多翻 200 页，兜底防死循环
MAX_DEPTH = 12           # 递归深度上限
MAX_RETRIES = 3
RETRY_BACKOFF = 0.8


@dataclass(slots=True)
class DirectLink:
    """一条可用直链。"""

    url: str
    file: RemoteFile
    via: str          # preview / download，便于日志区分
    expires_in: int = 0   # 秒；0 表示未知

    @property
    def is_public(self) -> bool:
        """dl-c-* 公开 CDN：可直接交给下载器，无需任何鉴权。"""
        host = self.url.split("/")[2] if "//" in self.url else ""
        return host.startswith("dl-c-")


def parse_share_key(url_or_key: str) -> str:
    """从分享链接里取出 pwd_id；也接受直接给的 key。"""
    text = (url_or_key or "").strip()
    if not text:
        raise ValueError("分享链接为空")
    if "pan.quark.cn/s/" in text:
        text = text.split("pan.quark.cn/s/", 1)[1]
    else:
        text = text.rsplit("/", 1)[-1]
    key = text.split("?")[0].split("#")[0].split("&")[0].strip()
    if not key:
        raise ValueError("无法从链接中解析出分享 ID")
    return key


def _guess_ttl(url: str) -> int:
    """从 auth_key=<ts>-<size>-<ttl>-<sig> 取出有效期秒数。"""
    try:
        query = url.split("?", 1)[1]
        for pair in query.split("&"):
            if pair.startswith("auth_key="):
                parts = pair.split("=", 1)[1].split("-")
                if len(parts) >= 3 and parts[2].isdigit():
                    return int(parts[2])
    except Exception:
        pass
    return 0


class QuarkClient:
    """一个分享的解析器。用 with 语句管理连接。"""

    def __init__(self, share: str, password: str = "", *, timeout: float = 30.0) -> None:
        self.share_key = parse_share_key(share)
        self.password = (password or "").strip()
        self.timeout = timeout
        self._stoken: str = ""
        self._info = ShareInfo(share_key=self.share_key)
        self._pc = httpx.Client(headers=PC_HEADERS, timeout=timeout, follow_redirects=True)
        self._h5 = httpx.Client(headers=H5_HEADERS, timeout=timeout, follow_redirects=True)

    # ---------- 生命周期 ----------

    def __enter__(self) -> "QuarkClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        for client in (self._pc, self._h5):
            try:
                client.close()
            except Exception:
                pass

    # ---------- 底层请求 ----------

    def _request(self, method: str, url: str, *, client: httpx.Client | None = None, **kwargs: object) -> dict:
        """带重试的请求；统一把业务错误翻译成明确异常。"""
        client = client or self._pc
        last_error: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                response = client.request(method, url, **kwargs)  # type: ignore[arg-type]
            except httpx.HTTPError as exc:
                last_error = NetworkError(f"{url} 请求失败: {exc}")
                self._sleep(attempt)
                continue

            if response.status_code >= 500:
                last_error = NetworkError(f"{url} 服务端错误 HTTP {response.status_code}")
                self._sleep(attempt)
                continue

            try:
                payload = response.json()
            except ValueError:
                last_error = NetworkError(f"{url} 返回非 JSON（HTTP {response.status_code}）")
                self._sleep(attempt)
                continue

            self._raise_for_payload(url, payload)
            return payload

        raise last_error or NetworkError(f"{url} 请求失败")

    @staticmethod
    def _sleep(attempt: int) -> None:
        time.sleep(RETRY_BACKOFF * (attempt + 1))

    @staticmethod
    def _raise_for_payload(url: str, payload: dict) -> None:
        code = payload.get("code")
        message = payload.get("message") or ""
        if code == 0:
            return
        if code == CODE_SIZE_LIMIT or "size limit" in message:
            raise ContentLimitError(f"大文件限制（code={code}），需走 H5 预览")
        if code == CODE_VIOLATION or "违规" in message:
            raise ShareBlockedError(f"夸克判定分享违规（code={code}）: {message}")
        if "提取码" in message or "passcode" in message.lower():
            raise PasswordRequiredError(f"需要提取码或提取码错误: {message}")
        if "分享已失效" in message or "不存在" in message or code in (41004, 41006):
            raise ShareExpiredError(f"分享已失效: {message or code}")
        raise QuarkApiError(url, code, message)

    # ---------- 第一步：token ----------

    def _fetch_token(self) -> str:
        payload = self._request(
            "POST",
            TOKEN_URL,
            params={"pr": "ucpro", "fr": "pc"},
            json={"pwd_id": self.share_key, "passcode": self.password},
        )
        data = payload.get("data") or {}
        stoken = data.get("stoken") or ""
        if not stoken:
            raise ShareExpiredError("拿不到 stoken：分享可能已失效，或需要提取码")

        self._stoken = stoken
        self._info = ShareInfo(
            share_key=self.share_key,
            title=data.get("title") or "",
            share_url=f"https://pan.quark.cn/s/{self.share_key}",
            file_num=0,
            expired_type=int(data.get("expired_type") or 0),
        )
        return stoken

    @property
    def info(self) -> ShareInfo:
        return self._info

    @property
    def stoken(self) -> str:
        """本次会话的 stoken；与 fid_token 绑定，跨阶段要一起带过去。"""
        return self._stoken

    def adopt_session(self, stoken: str) -> None:
        """沿用另一个实例解析出的会话，避免重新取 token。

        必须这么做：fid_token 属于某一次 stoken 会话，换会话后
        download 接口会返回 41020「转存文件token校验异常」（实测）。
        """
        if stoken:
            self._stoken = stoken
            if not self._info.share_url:
                self._info.share_url = f"https://pan.quark.cn/s/{self.share_key}"

    # ---------- 第二步：列目录 ----------

    def _list_dir(self, pdir_fid: str) -> Iterator[dict]:
        """逐页产出目录项；空列表即结束（F15）。"""
        for page in range(1, MAX_PAGES + 1):
            payload = self._request(
                "GET",
                DETAIL_URL,
                params={
                    "pr": "ucpro",
                    "fr": "pc",
                    "pwd_id": self.share_key,
                    "stoken": self._stoken,
                    "pdir_fid": pdir_fid or "0",
                    "force": "0",
                    "_page": str(page),
                    "_size": str(PAGE_SIZE),
                    "_fetch_banner": "0",
                    "_fetch_share": "1" if page == 1 else "0",
                    "_fetch_total": "1",
                    "_sort": "file_type:asc,file_name:asc",
                },
            )
            data = payload.get("data") or {}
            items = data.get("list") or []

            if page == 1:
                share_meta = data.get("share") or {}
                if share_meta:
                    self._info.title = share_meta.get("title") or self._info.title
                    self._info.file_num = int(share_meta.get("file_num") or 0)

            if not items:
                return
            for item in items:
                yield item
            if len(items) < PAGE_SIZE:
                return

    @staticmethod
    def _is_folder(item: dict) -> bool:
        if item.get("dir"):
            return True
        file_type = item.get("file_type")
        return file_type == 0 and not item.get("file")

    # ---------- 对外：整个文件树 ----------

    def list_files(self, *, max_depth: int = MAX_DEPTH) -> FileTree:
        """递归列出分享里的全部文件。"""
        if not self._stoken:
            self._fetch_token()

        tree = FileTree(info=self._info)
        seen_folders: set[str] = set()

        def walk(pdir_fid: str, path: tuple[str, ...], depth: int) -> None:
            if depth > max_depth:
                return
            tree.folders_scanned += 1
            for item in self._list_dir(pdir_fid):
                name = item.get("file_name") or ""
                fid = item.get("fid") or ""
                if not fid:
                    continue
                if self._is_folder(item):
                    if fid in seen_folders:
                        continue
                    seen_folders.add(fid)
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
        tree.info = self._info
        return tree

    # ---------- 第三步：取直链 ----------

    def get_direct_link(self, file: RemoteFile) -> DirectLink:
        """取一个文件的直链：先 preview（21 小时、免鉴权），失败再试 download。"""
        if not self._stoken:
            self._fetch_token()

        try:
            url = self._preview_link(file)
            return DirectLink(url=url, file=file, via="preview", expires_in=_guess_ttl(url))
        except (PreviewUnavailableError, QuarkApiError):
            pass

        url = self._download_link(file)
        return DirectLink(url=url, file=file, via="download", expires_in=_guess_ttl(url))

    def _preview_link(self, file: RemoteFile) -> str:
        """H5 预览签发的公开 CDN 地址（dl-c-*）。"""
        payload = self._request(
            "GET",
            PREVIEW_URL,
            client=self._h5,
            params={
                "fid": file.fid,
                "fid_token": file.fid_token,
                "fr": "h5",
                "pr": "ucpro",
                "pwd_id": self.share_key,
                "stoken": self._stoken,
            },
        )
        data = payload.get("data") or {}
        url = data.get("download_url") or ""
        if not url:
            raise PreviewUnavailableError(f"H5 预览未签发地址: {file.name}")
        return url

    def _download_link(self, file: RemoteFile) -> str:
        """访客直链。>10MiB 会抛 ContentLimitError；小文件需同会话 Cookie。"""
        body: dict = {"fids": [file.fid], "pwd_id": self.share_key, "stoken": self._stoken}
        if file.fid_token:
            body["fids_token"] = [file.fid_token]

        payload = self._request(
            "POST", DOWNLOAD_URL, params={"pr": "ucpro", "fr": "pc"}, json=body
        )
        data = payload.get("data")
        if isinstance(data, list) and data:
            url = data[0].get("download_url") or ""
            if url:
                return url
        raise PreviewUnavailableError(f"未能获取直链: {file.name}")

    def download_headers(self, link: DirectLink) -> dict[str, str]:
        """下载器需要的额外请求头。

        公开 CDN（dl-c-*）不需要任何头；
        访客直链（dl-guest-*）必须带本次会话的 __sdid + __pugs（F12）。
        """
        if link.is_public:
            return {}
        cookies = []
        for client in (self._pc, self._h5):
            for cookie in client.cookies.jar:
                if cookie.name in ("__sdid", "__pugs", "__pus"):
                    cookies.append(f"{cookie.name}={cookie.value}")
        if not cookies:
            return {}
        return {"Cookie": "; ".join(dict.fromkeys(cookies))}
