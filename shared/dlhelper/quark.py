from __future__ import annotations
import time
from dataclasses import dataclass
from typing import Iterator
import httpx
from dlhelper.errors import (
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
from dlhelper.models import FileTree, RemoteFile, ShareInfo
TOKEN_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
DOWNLOAD_URL = "https://drive-pc.quark.cn/1/clouddrive/file/download"
PREVIEW_URL = "https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview"
PC_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 "
    "Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch"
)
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
    url: str
    file: RemoteFile
    via: str          # preview / download，便于日志区分
    expires_in: int = 0   # 秒；0 表示未知
    @property
    def is_public(self) -> bool:
        host = self.url.split("/")[2] if "//" in self.url else ""
        return host.startswith("dl-c-")
def parse_share_key(url_or_key: str) -> str:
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
    def __init__(self, share: str, password: str = "", *, timeout: float = 30.0) -> None:
        self.share_key = parse_share_key(share)
        self.password = (password or "").strip()
        self.timeout = timeout
        self._stoken: str = ""
        self._info = ShareInfo(share_key=self.share_key)
        self._pc = httpx.Client(headers=PC_HEADERS, timeout=timeout, follow_redirects=True)
        self._h5 = httpx.Client(headers=H5_HEADERS, timeout=timeout, follow_redirects=True)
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
    def _request(self, method: str, url: str, *, client: httpx.Client | None = None, **kwargs: object) -> dict:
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
        return self._stoken
    def adopt_session(self, stoken: str) -> None:
        if stoken:
            self._stoken = stoken
            if not self._info.share_url:
                self._info.share_url = f"https://pan.quark.cn/s/{self.share_key}"
    def _list_dir(self, pdir_fid: str) -> Iterator[dict]:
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
    def list_files(self, *, max_depth: int = MAX_DEPTH) -> FileTree:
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
    def get_direct_link(self, file: RemoteFile) -> DirectLink:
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
