"""百度网盘分享解析客户端（原生协议，不走第三方解析站）。

链路（参数取自 baiduwp-php 与 BaiduPCS-Go 的实测实现）：
- list    : POST /share/wxlist       -> 文件列表 + seckey + shareid + uk
- sign    : GET  /share/tplconfig    -> sign + timestamp（服务端签发，约 300 秒）
- seckey  : base64url 变体解码       -> randsk（- ~ _ 换成 + = /）
- dlink   : POST /api/sharedownload  -> dlink（约 8 小时）
- 下载     : 必须同时带 UA(LogStatistic) 与 Cookie，只带 UA 会 403

关键实测（2026-12-10）：
- 完全不带 Cookie 一律 9019；带一份匿名 Cookie（访问首页即可拿到）就能解析。
- 大文件（约 50MB+）只回加密串，与登录无关，走 baidu_transfer 的转存路径。
- 转存能力在大文件唯一可行，见 baidu_transfer.py；纯工具函数在 baidu_parse.py。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Iterator

import httpx

from .errors import (
    ERRNO_INVALID_PASSWORD,
    ERRNO_NEED_PASSWORD,
    ERRNO_NOT_LOGIN,
    ERRNO_RATE_LIMIT,
    ERRNO_SHARE_EXPIRED,
    BaiduApiError,
    BaiduCaptchaError,
    BaiduPasswordRequiredError,
    BaiduRateLimitError,
    BaiduShareExpiredError,
    BaiduTokenError,
    NetworkError,
)
from .baidu_transfer import TransferMixin
from .models import FileTree, RemoteFile, ShareInfo
from .baidu_parse import (
    BROWSER_UA,
    DOWNLOAD_UA,
    urlquote,
    retry_sleep,
    DirectLink,
    ShareRef,
    decode_seckey,
    parse_share_link,
    split_surl,
)

# channel/version/clienttype/web 缺一个就整体回 9019「need verify」（实测）
WXLIST_URL = "https://pan.baidu.com/share/wxlist?channel=weixin&version=2.2.2&clienttype=25&web=1"
TPLCONFIG_URL = "https://pan.baidu.com/share/tplconfig"
# clienttype 只能取 0 或省略；12/8 会被拦成 9019/8001（实测）
SHAREDOWNLOAD_URL = "https://pan.baidu.com/api/sharedownload?app_id=250528&channel=chunlei&web=1"

# tplconfig 要求 netdisk;pan.baidu.com，wxlist 只认 netdisk，混用会 errno=2
SIGN_UA = "netdisk;pan.baidu.com"
LIST_UA = "netdisk"
# dlink 的 302 与最终地址都按 UA 做校验，必须固定
LOG_UA = "LogStatistic"

PAGE_SIZE = 1000        # 实测上限，再多也返回 1000
MAX_PAGES = 100
MAX_DEPTH = 12
SIGN_TTL = 300          # 服务端签发凭据有效期（秒）
SMALL_FILE = 5 * 1024 * 1024   # 5MiB 以下可直接用 dlink
DLINK_TTL = 8 * 3600    # dlink 有效期约 8 小时
ENC_RETRY_DELAY = 7.0
MAX_RETRIES = 3

class BaiduClient(TransferMixin):
    """一个百度分享的解析器。用 with 管理连接。

    转存能力（大文件唯一可行路径）在 TransferMixin，见 baidu_transfer.py。
    """

    def __init__(
        self,
        share: str,
        password: str = "",
        bduss: str = "",
        stoken: str = "",
        *,
        timeout: float = 30.0,
    ) -> None:
        if isinstance(share, str):
            ref = parse_share_link(share)
        else:
            # 兼容两种 ShareRef：本模块的（字段 surl）与 extract.py 的
            # （字段 key + netdisk）。两者同名但不同类，不能只判 isinstance，
            # 否则会静默丢掉提取码，表现为「提取码明明给了却报提取码错误」。
            ref = ShareRef(
                surl=str(getattr(share, "surl", "") or getattr(share, "key", "")),
                password=str(getattr(share, "password", "") or ""),
            )
        self.surl = ref.surl
        # 显式 password 为空时回落到 ShareRef 自带的提取码（从链接文本里抽到的）
        self.password = (password or getattr(ref, "password", "") or "").strip()
        self.bduss = _normalize_bduss(bduss)
        self._stoken = _normalize_cookie_value(stoken, "STOKEN")
        self.timeout = timeout
        self.share_key = self.surl

        self._sign = ""
        self._timestamp = ""
        self._signed_at = 0.0
        self._shareid = ""
        self._uk = ""
        self._randsk = ""
        self._info = ShareInfo(share_key=self.surl, share_url=ref.url)

        # 完全不带 Cookie 一律 9019；带一份匿名 Cookie 即可解析
        self._anon_cookie = ""
        self._anon_ready = False

        self._http = httpx.Client(timeout=timeout, follow_redirects=False)
        self._browse = httpx.Client(timeout=timeout, follow_redirects=True)

    # ---------- 生命周期 ----------

    def __enter__(self) -> "BaiduClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        for client in (self._http, self._browse):
            try:
                client.close()
            except Exception:
                pass

    @property
    def info(self) -> ShareInfo:
        return self._info

    @property
    def stoken(self) -> str:
        """与夸克接口对齐的会话令牌位：百度侧就是 BDUSS。"""
        return self.bduss

    def adopt_session(self, stoken: str) -> None:
        """沿用另一实例的账号凭据，避免重复登录。"""
        if stoken:
            self.bduss = stoken

    # ---------- Cookie ----------

    def _ensure_anon_cookie(self) -> str:
        """拿一份匿名 Cookie。

        实测（2026-12-10）：请求里**完全没有 Cookie** 时，wxlist / tplconfig /
        sharedownload 三个接口一律回 errno=9019「need verify」；而只要带上
        访问首页拿到的 BAIDUID 等匿名 Cookie，就能正常解析并拿到明文直链。
        这正是「百度链接可以像夸克一样免登录解析」成立的原因。
        """
        if self._anon_ready:
            return self._anon_cookie
        self._anon_ready = True
        try:
            response = self._browse.get(
                "https://pan.baidu.com/",
                headers={"User-Agent": BROWSER_UA},
            )
            pairs = [f"{k}={v}" for k, v in response.cookies.items()]
            self._anon_cookie = "; ".join(pairs)
        except httpx.HTTPError:
            self._anon_cookie = ""
        return self._anon_cookie

    def _cookie_header(self, *, include_bduss: bool = True) -> str:
        parts = []
        anon = self._ensure_anon_cookie()
        if anon:
            parts.append(anon)
        if include_bduss and self.bduss:
            parts.append(f"BDUSS={self.bduss}")
        if self._stoken:
            # 转存与网盘内取链必须带 STOKEN，只有 BDUSS 会被判登录态不完整
            parts.append(f"STOKEN={self._stoken}")
        if self._randsk:
            parts.append(f"BDCLND={self._randsk}")
        return "; ".join(parts)

    def _require_login(self) -> None:
        """百度不强制登录：只保证有一份可用 Cookie。"""
        self._ensure_anon_cookie()

    # ---------- 底层请求 ----------

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        client: httpx.Client | None = None,
        **kwargs: object,
    ) -> dict:
        client = client or self._http
        last_error: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                response = client.request(method, url, headers=headers, **kwargs)  # type: ignore[arg-type]
            except httpx.HTTPError as exc:
                last_error = NetworkError(f"{url} 请求失败: {exc}")
                retry_sleep(attempt)
                continue

            if response.status_code == 429:
                raise BaiduRateLimitError(f"{url} 触发频率限制（HTTP 429）")
            if response.status_code >= 500:
                last_error = NetworkError(f"{url} 服务端错误 HTTP {response.status_code}")
                retry_sleep(attempt)
                continue

            try:
                payload = response.json()
            except ValueError:
                last_error = NetworkError(f"{url} 返回非 JSON（HTTP {response.status_code}）")
                retry_sleep(attempt)
                continue

            self._raise_for_payload(url, payload, status=response.status_code)
            return payload

        raise last_error or NetworkError(f"{url} 请求失败")

    @staticmethod
    def _raise_for_payload(url: str, payload: dict, *, status: int | None = None) -> None:
        errno = payload.get("errno")
        # errtype 才是真正的错误分类：实测 errno 普遍是 -130，
        # 而 mispw_9 / mis_105 / mis_2 这些细节只出现在 errtype 里。
        errtype = str(payload.get("errtype") or "")
        if errtype == "0": errtype = ""
        if errno in (0, None) and not errtype:
            return
        try:
            code = int(errno)
        except (TypeError, ValueError):
            code = None
        message = str(payload.get("show_msg") or payload.get("error_msg")
                      or payload.get("errmsg") or "")

        d = payload.get("data") or {}
        if code == -130 and not errtype:
            if isinstance(d, dict) and (d.get("list") or d.get("title")): return
            raise BaiduShareExpiredError("分享失效或取消（-130）")

        # 实测映射（2026-12-10，匿名访问公开分享）
        if errtype in ("mispwd-9", "mispw_9"):
            raise BaiduPasswordRequiredError(
                f"需要提取码或提取码错误（errno={errno}, errtype={errtype}）")
        if errtype == "mis_105":
            raise BaiduShareExpiredError(
                f"分享不存在或已失效（errno={errno}, errtype={errtype}）")
        if errtype in ("mis_2", "mis_4"):
            raise BaiduShareExpiredError(
                f"目录不存在或分享结构异常（errno={errno}, errtype={errtype}）")
        if errtype == "mis_101":
            raise BaiduApiError(url, -130, f"need verify / 风控（errtype={errtype}）")

        if code == ERRNO_NOT_LOGIN:
            raise BaiduTokenError(f"账号未登录或 BDUSS 已失效（errno={code}）: {message}")
        if code in (ERRNO_NEED_PASSWORD,):
            raise BaiduPasswordRequiredError(f"分享需要提取码（errno={code}）")
        if code in (ERRNO_INVALID_PASSWORD,):
            raise BaiduPasswordRequiredError(f"提取码错误（errno={code}）")
        if code == -20:
            raise BaiduCaptchaError(f"触发验证码（errno=-20），需稍后重试或更换网络")
        if code == ERRNO_RATE_LIMIT:
            raise BaiduRateLimitError(f"操作过于频繁（errno={code}）")
        if code == ERRNO_SHARE_EXPIRED:
            raise BaiduShareExpiredError(f"分享已失效（errno={code}）")
        if code in (0, 10):
            raise BaiduShareExpiredError(f"分享文件已被删除或已过期（errno={code}）")
        if code == 3:
            raise BaiduShareExpiredError(f"分享内容因违规无法访问（errno=3）")
        if code in (-9, 116):
            raise BaiduShareExpiredError(f"分享不存在或链接错误（errno={code}）")
        if code == 118:
            raise BaiduApiError(url, code, "没有下载权限：sekey 缺失或错误")
        raise BaiduApiError(url, code, message)

    # ---------- 第一步：签名 ----------

    def _fetch_sign(self, *, force: bool = False) -> tuple[str, str]:
        """取 sign 与 timestamp；有效期 SIGN_TTL 秒，过期重取。"""
        if not force and self._sign and (time.time() - self._signed_at) < SIGN_TTL - 10:
            return self._sign, self._timestamp

        surl, uk, share_id = split_surl(self.surl)
        params: dict[str, str] = {"fields": "sign,timestamp", "channel": "chunlei",
                                  "web": "1", "app_id": "250528", "clienttype": "0"}
        if surl:
            params["surl"] = surl
        if share_id:
            params["shareid"] = share_id
        if uk:
            params["uk"] = uk

        payload = self._request("GET", TPLCONFIG_URL, params=params, headers={
            "User-Agent": SIGN_UA,
            "Cookie": self._cookie_header(),
        })
        data = payload.get("data") or {}
        sign = str(data.get("sign") or "")
        timestamp = str(data.get("timestamp") or "")
        if not sign or not timestamp:
            raise BaiduApiError(TPLCONFIG_URL, payload.get("errno"), "未签发 sign")

        self._sign, self._timestamp = sign, timestamp
        self._signed_at = time.time()
        return sign, timestamp

    # ---------- 第二步：列目录 ----------

    def _list_dir(self, directory: str, *, is_root: bool) -> Iterator[dict]:
        """逐页列出目录项。"""
        surl, uk, share_id = split_surl(self.surl)
        tail = f"&uk={uk}&shareid={share_id}" if share_id else f"&shorturl={surl}"
        headers = {
            "User-Agent": LIST_UA,
            "Cookie": self._cookie_header(),
            "Referer": "https://pan.baidu.com/disk/home",
        }

        for page in range(1, MAX_PAGES + 1):
            body = (
                f"{tail}&dir={urlquote(directory)}&root={'1' if is_root and page == 1 else '0'}"
                f"&pwd={urlquote(self.password)}&page={page}&num={PAGE_SIZE}&order=time"
            )
            payload = self._request(
                "POST", WXLIST_URL, headers={
                    **headers, "Content-Type": "application/x-www-form-urlencoded"},
                content=body.encode("utf-8"),
            )
            data = payload.get("data") or {}
            items = data.get("list") or []

            if page == 1:
                self._randsk = decode_seckey(str(data.get("seckey") or ""))
                self._shareid = str(data.get("shareid") or "")
                self._uk = str(data.get("uk") or "")

            if not items:
                return
            for item in items:
                yield item
            if len(items) < PAGE_SIZE:
                return

    @staticmethod
    def _is_folder(item: dict) -> bool:
        # 根目录的 isdir 实测会返回字符串 "0"/"1"，不能直接当真值用
        return str(item.get("isdir", "0")).strip() in ("1", "true", "True")

    def list_files(self, *, max_depth: int = MAX_DEPTH) -> FileTree:
        """递归列出分享里的全部文件。"""
        self._require_login()

        tree = FileTree(info=self._info)
        seen: set[str] = set()

        def walk(directory: str, path: tuple[str, ...], depth: int) -> None:
            if depth > max_depth:
                return
            tree.folders_scanned += 1
            for item in self._list_dir(directory, is_root=(depth == 0)):
                name = str(item.get("server_filename") or item.get("filename") or "")
                if self._is_folder(item):
                    folder_path = str(item.get("path") or "")
                    if not folder_path or folder_path in seen:
                        continue
                    seen.add(folder_path)
                    walk(folder_path, path + (name,), depth + 1)
                else:
                    fs_id = str(item.get("fs_id") or "")
                    if not fs_id:
                        continue
                    tree.files.append(
                        RemoteFile(
                            fid=fs_id,
                            name=name,
                            size=int(item.get("size") or 0),
                            fid_token=self._randsk,
                            path=path,
                            updated_at=int(item.get("server_ctime") or 0),
                        )
                    )

        walk("", (), 0)
        tree.info = self._info
        return tree

    # ---------- 第三步：取直链 ----------

    def get_direct_link(self, file: RemoteFile) -> DirectLink:
        """取一个文件的直链；先拿 dlink，再解 302 得到真实地址。"""
        self._require_login()
        if not self._randsk:
            self.list_files()

        try:
            dlink = self._sharedownload(file)
        except BaiduTokenError:
            # 大文件分享接口只回加密串（实测约 50MB 以上），
            # 唯一出路是转存到自己网盘再取链。
            if self.bduss:
                return self.transfer_and_link(file)
            raise

        real = self._resolve_real_link(dlink) if file.size > SMALL_FILE else ""
        return DirectLink(
            url=real or dlink,
            file=file,
            via="sharedownload" if real else "dlink",
            expires_in=DLINK_TTL,
        )


    def _sharedownload(self, file: RemoteFile, *, retried: bool = False) -> str:
        sign, timestamp = self._fetch_sign()
        randsk = file.fid_token or self._randsk
        if not randsk:
            raise BaiduApiError(SHAREDOWNLOAD_URL, 118, "缺少 seckey，无法取链")

        params = {"sign": sign, "timestamp": timestamp}
        body = {
            "encrypt": "0",
            "extra": '{"sekey":"' + randsk.replace('"', "") + '"}',
            "fid_list": f"[{file.fid}]",
            "primaryid": self._shareid,
            "uk": self._uk,
            "product": "share",
            "type": "nolimit",
        }
        payload = self._request(
            "POST", SHAREDOWNLOAD_URL, params=params,
            headers={
                "User-Agent": DOWNLOAD_UA,
                "Cookie": self._cookie_header(),
                "Referer": "https://pan.baidu.com/disk/home",
            },
            data=body,
        )
        raw = payload.get("list")
        # 匿名/无有效账号时，百度返回的是 AES 加密串而不是 URL（实测 2026-12-10）。
        # 长度 300+ 且不含 "http" 的 base64 串即为此情形，只有真实账号能解。
        if isinstance(raw, str) and raw and "http" not in raw:
            # 实测：ENC 主要出现在短时间连续请求之后（限流），
            # 间隔重试即可恢复成明文直链；超大文件仍可能稳定返回 ENC。
            if not retried:
                time.sleep(ENC_RETRY_DELAY)
                return self._sharedownload(file, retried=True)
            hint = (
                "已配置 BDUSS，说明是文件本身不签发直链"
                if self.bduss
                else "未配置 BDUSS，可尝试设置 DLHELPER_BAIDU_BDUSS"
            )
            raise BaiduTokenError(
                f"百度未签发直链（{file.size_text}）：sharedownload 返回加密串。"
                f"{hint}；已重试 {ENC_RETRY_DELAY:.0f}s。"
            )
        url = ""
        if isinstance(raw, list) and raw:
            first = raw[0]
            url = str(first.get("dlink") or "") if isinstance(first, dict) else str(first)
        elif isinstance(raw, str):
            url = raw
        if not url:
            raise BaiduApiError(SHAREDOWNLOAD_URL, payload.get("errno"), "未返回 dlink")
        return url


    def download_headers(self, link: DirectLink) -> dict[str, str]:
        """下载器必须带的请求头。

        实测（2026-12-10，真实 BDUSS）：
        - dlink 会 302 到 *.baidupcs.com，跟随后的真实地址接受 Range，回 206；
        - 只带 UA 会 403，必须同时把会话 Cookie 带上。
        """
        headers = {"User-Agent": LOG_UA}
        cookie = self._cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        return headers


def urlquote(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")

def _normalize_cookie_value(value: str, name: str) -> str:
    """从「整段 Cookie」或「NAME=值」里取出指定项的值。

    允许用户直接粘贴浏览器里的整条 Cookie 串，省去手工拆分。
    """
    raw = (value or "").strip()
    if not raw:
        import os

        raw = (os.environ.get(f"DLHELPER_BAIDU_{name}") or "").strip()
    if not raw:
        return ""
    if f"{name}=" in raw:
        raw = raw.split(f"{name}=", 1)[1]
    return raw.split(";", 1)[0].strip()


def _normalize_bduss(value: str) -> str:
    """允许传整段 Cookie 或 "BDUSS=xxx" 形式，统一取出 BDUSS 值。"""
    raw = (value or "").strip()
    if not raw:
        import os

        raw = (os.environ.get("DLHELPER_BAIDU_BDUSS") or "").strip()
    if not raw:
        return ""
    if "BDUSS=" in raw:
        raw = raw.split("BDUSS=", 1)[1]
    return raw.split(";", 1)[0].strip()
