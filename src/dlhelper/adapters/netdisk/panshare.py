"""蓝奏云优享 / 小飞机盘：两家共用一套接口，只换域名与密钥。

实测依据（2026-12-11 抓源码核对，见 docs/decisions-netdisks.md）：
- 列表   : POST {base}/{unproved}/recommend/list  shareId + uuid + timestamp
- 目录   : POST {base}/{unproved}/share/list      文件夹分享时逐层列
- 直链   : GET  {base}/{unproved}/file/redirect   downloadId + auth 两段 AES 签名 → 302
- 反爬   : 中间页含 `var arg1='...'`，需带 acw_sc__v2 Cookie 重放

两家 `base` / `密钥` / `路径前缀` 不同，其余逐字一致，所以做成一个基类
`PanShareProvider` + 两个 `_Site` 常量表，避免复制两份代码（复制的那份一定会漂移）。
"""

from __future__ import annotations

import random
import string
import time
from dataclasses import dataclass

import httpx

from ...core.errors import NetworkError, PasswordRequiredError, ShareExpiredError
from ...core.models import FileTree, RemoteFile, ShareInfo
from ...core.signing import acw_sc_v2, extract_arg1, sign_hex, sign_hex_iz

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MAX_RETRIES = 3
RETRY_BACKOFF = 0.8
PAGE_LIMIT = 60


@dataclass(frozen=True, slots=True)
class _Site:
    """一个站点的全部差异点。"""

    base: str            # 例如 https://api.ilanzou.com
    unproved: str        # 免登录前缀，优享是 unproved，飞机盘是 ws
    site: str            # 站点根，用于 Origin / Referer
    signer: object       # 签名函数：明文 → 十六进制

    def sign(self, text: str) -> str:
        return self.signer(text)  # type: ignore[operator]


ILANZOU = _Site(
    base="https://apis.ilanzou.com",
    unproved="unproved",
    site="https://www.ilanzou.com",
    signer=sign_hex_iz,
)

FEIJIPAN = _Site(
    base="https://api.feijipan.com",
    unproved="ws",
    site="https://www.feijipan.com",
    signer=sign_hex,
)


def _new_uuid() -> str:
    """21 位随机串。

    飞机盘的会员接口要求固定格式的 uuid（字母数字与 `-_`），
    用 UUID4 的 36 位会被拒，所以这里自己生成。
    """
    alphabet = string.ascii_letters + string.digits + "-_"
    return "".join(random.choice(alphabet) for _ in range(21))


def _share_id(url: str) -> str:
    """从 `https://www.ilanzou.com/s/XXXX` 里取分享 key。

    key 里可能有 `-` 和 `_`，不能用字母数字正则截断（那样会少字符，
    表现为「分享不存在」）。
    """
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


class PanShareProvider:
    """蓝奏云优享 / 小飞机盘的 Provider 实现基类。"""

    name = "pan"
    site: _Site = ILANZOU

    def __init__(self, url: str, password: str = "", *, timeout: float = 30.0) -> None:
        self.share_key = _share_id(url)
        self.password = (password or "").strip()
        self.timeout = timeout
        self._uuid = _new_uuid()
        self._info = ShareInfo(share_key=self.share_key, share_url=url)
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            headers={
                "User-Agent": UA,
                "Accept": "application/json, text/plain, */*",
                "Origin": self.site.site,
                "Referer": self.site.site + "/",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )
        self._opened = False

    # ---- 生命周期 ----

    def open(self) -> None:
        if self._opened:
            return
        self._opened = True
        # 会员接口必须先打一次且固定 uuid，否则后续列表会回空。
        # 这是 2024-05-12 飞机盘的规则改动，优享同构；返回值本身没用。
        try:
            self._post(f"/{self.site.unproved}/buy/vip/list")
        except NetworkError:
            pass

    def __enter__(self) -> "PanShareProvider":
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass

    # ---- 底层 ----

    def _stamp(self) -> str:
        """时间戳参数：毫秒数再走一遍本站 AES 签名。"""
        return self.site.sign(str(int(time.time() * 1000)))

    def _common_params(self) -> list[tuple[str, str]]:
        return [
            ("uuid", self._uuid),
            ("devType", "6"),
            ("devCode", self._uuid),
            ("devModel", "chrome"),
            ("devVersion", "127"),
            ("appVersion", ""),
            ("timestamp", self._stamp()),
            ("extra", "2"),
        ]

    def _request(self, method: str, path: str, *, extra: dict | None = None) -> dict:
        url = f"{self.site.base}/{self.site.unproved}{path}"
        params = self._common_params()
        if extra:
            params.extend((str(k), str(v)) for k, v in extra.items())

        last: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                response = self._client.request(method, url, params=params)
            except httpx.HTTPError as exc:
                last = NetworkError(f"{path} 请求失败：{exc}")
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue

            text = response.text or ""

            # 反爬中间页：换 cookie 重放一次（不是空响应，必须识别出来）
            arg1 = extract_arg1(text)
            if arg1:
                cookie = acw_sc_v2(arg1)
                if cookie:
                    self._client.cookies.set("acw_sc__v2", cookie)
                    try:
                        response = self._client.request(method, url, params=params)
                        text = response.text or ""
                    except httpx.HTTPError as exc:
                        last = NetworkError(f"{path} 重放失败：{exc}")
                        continue
                if extract_arg1(text):
                    raise PasswordRequiredError(f"{self.name}：反爬校验未通过，稍后重试")

            if response.status_code >= 500:
                last = NetworkError(f"{path} 服务端错误 HTTP {response.status_code}")
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue

            try:
                payload = response.json()
            except ValueError:
                last = NetworkError(f"{path} 返回非 JSON（HTTP {response.status_code}）")
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue

            code = payload.get("code")
            if code in (200, 0, "200"):
                return payload
            message = payload.get("msg") or payload.get("message") or ""
            if "密码" in message or "code" == "password":
                raise PasswordRequiredError(f"{self.name}：{message or '需要提取码'}")
            raise ShareExpiredError(f"{self.name}：{message or code}")
        raise last or NetworkError(f"{path} 请求失败")

    def _post(self, path: str, extra: dict | None = None) -> dict:
        return self._request("POST", path, extra=extra)

    def _get(self, path: str, extra: dict | None = None) -> dict:
        return self._request("GET", path, extra=extra)

    # ---- 能力 ----

    def list_files(self) -> FileTree:
        """列出分享里的文件。

        分享的形态有两种，接口不同：
        - 单文件分享：`recommend/list` 直接给出 `list[0].fileList`
        - 文件夹分享：`recommend/list` 只给 folderId，要按 `share/list` 翻页

        实测（2026-12-11）：单文件分享里 `fileList` 只有一项且 `fileType==1`；
        文件夹分享给 `fileType==2`，此时必须走第二套接口，否则会拿到空树。
        """
        payload = self._post("/recommend/list", extra={"shareId": self.share_key, "type": 0})
        rows = payload.get("list") or []
        if not rows:
            raise ShareExpiredError(f"{self.name}：分享内容为空（可能已失效或需要提取码）")

        head = rows[0] or {}
        self._info.title = head.get("shareName") or head.get("fileName") or self._info.title

        tree = FileTree(info=self._info)
        entries = head.get("fileList") or []
        if not entries:
            raise ShareExpiredError(f"{self.name}：分享里没有文件")

        first = entries[0] or {}
        if int(first.get("fileType") or 1) == 2:
            folder_id = str(first.get("folderId") or "")
            self._walk(folder_id, (), tree)
        else:
            for item in entries:
                tree.files.append(self._to_remote(item, ()))

        self._info.file_num = len(tree.files)
        tree.info = self._info
        return tree

    def _walk(self, folder_id: str, path: tuple[str, ...], tree: FileTree) -> None:
        """递归列文件夹分享。"""
        offset = 1
        while True:
            payload = self._post(
                "/share/list",
                extra={
                    "shareId": self.share_key,
                    "folderId": folder_id,
                    "offset": offset,
                    "limit": PAGE_LIMIT,
                },
            )
            items = payload.get("list") or []
            if not items:
                return
            tree.folders_scanned += 1
            for item in items:
                kind = int(item.get("fileType") or 1)
                if kind == 2:
                    sub = str(item.get("folderId") or "")
                    name = item.get("folderName") or ""
                    if sub:
                        self._walk(sub, path + (name,), tree)
                else:
                    tree.files.append(self._to_remote(item, path))

            total = int(payload.get("totalPage") or payload.get("total") or 0)
            if not total or offset >= total:
                return
            offset += 1

    def _to_remote(self, item: dict, path: tuple[str, ...]) -> RemoteFile:
        from ...core.signing import size_text_to_bytes

        kind = int(item.get("fileType") or 1)
        if kind == 2:
            name = item.get("folderName") or ""
            fid = str(item.get("folderId") or "")
        else:
            name = item.get("fileName") or ""
            fid = str(item.get("fileId") or "")
        size = item.get("fileSize")
        if isinstance(size, str):
            size_bytes = size_text_to_bytes(size)
        else:
            # 接口里 fileSize 的单位是 KiB，不是字节（实测）。
            size_bytes = int(size or 0) * 1024
        return RemoteFile(fid=fid, name=name, size=size_bytes, path=path)

    def get_direct_link(self, file: RemoteFile):
        """取直链：两段 AES 签名 → redirect → 302 Location。

        `downloadId` 签的是 `fileId|userId`，`auth` 签的是 `fileId|timestamp`。
        两段都必须是**同一家的密钥**，混用会回「下载失败」。
        """
        from ...quark import DirectLink

        payload = self._post("/recommend/list", extra={"shareId": self.share_key, "type": 0})
        rows = payload.get("list") or []
        head = rows[0] if rows else {}
        user_id = str(head.get("userId") or "")

        stamp = int(time.time() * 1000)
        download_id = self.site.sign(f"{file.fid}|{user_id}")
        auth = self.site.sign(f"{file.fid}|{stamp}")

        url = f"{self.site.base}/{self.site.unproved}/file/redirect"
        params = self._common_params()
        params.extend([
            ("downloadId", download_id),
            ("auth", auth),
            ("enable", "1"),
            ("shareId", self.share_key),
        ])

        for attempt in range(MAX_RETRIES):
            try:
                response = self._client.get(url, params=params)
            except httpx.HTTPError as exc:
                raise NetworkError(f"{self.name} 取直链失败：{exc}") from exc

            location = response.headers.get("location") or ""
            if location:
                return DirectLink(url=location, file=file, via="redirect", expires_in=0)

            if response.status_code == 200:
                # 部分文件类型返回 200 + JSON，而不是 3xx
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                candidate = body.get("url") or (body.get("data") or {}).get("url") or ""
                if candidate:
                    return DirectLink(url=candidate, file=file, via="json", expires_in=0)

            text = response.text or ""
            arg1 = extract_arg1(text)
            if arg1 and attempt == 0:
                cookie = acw_sc_v2(arg1)
                if cookie:
                    self._client.cookies.set("acw_sc__v2", cookie)
                    continue

            message = ""
            try:
                message = (response.json() or {}).get("msg") or ""
            except ValueError:
                pass
            raise ShareExpiredError(
                f"{self.name}：未签发直链（HTTP {response.status_code}）{message}"
            )

        raise NetworkError(f"{self.name}：取直链重试次数用尽")

    def download_headers(self, link) -> dict[str, str]:
        """CDN 只校验 Referer，不带就会拿到 403。"""
        return {
            "Referer": self.site.site + "/",
            "User-Agent": UA,
        }

    @property
    def session_token(self) -> str:
        return ""

    def adopt_session(self, token: str) -> None:
        return None