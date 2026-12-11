"""蓝奏云（lanzou）Provider。

实测依据（2026-12-11 抓源码核对，见 docs/decisions-netdisks.md）：
- 分享页 : GET  https://<域>/<key>            返回 HTML，可能夹一层反爬中间页
- 反爬   : 中间页含 `var arg1='...'`，算 `acw_sc__v2` Cookie 后重放
- 目录   : POST /filemoreajax.php              share 文件夹分享逐页
- 文件页 : iframe 指向 /fn?xxxx               新版把下载参数放进这个内页
- 签名   : 内页里的 `wp_sign` / `ajaxdata` + `var domain1/domain2`
- 取链   : POST <domain> downprocess           → {url, dom}，再拼 /file/xxx
- 302    : 最后一步必须**不跟随**重定向，从 Location 取真实直链

蓝奏云的主域一直在换（lanzou.com / lanzoui / lanzoux / lanzn …），
所以这里不写死域名，一律用「分享页自己给出的 domain1/domain2」。
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

import httpx

from ...core.errors import NetworkError, PasswordRequiredError, ShareExpiredError
from ...core.models import FileTree, RemoteFile, ShareInfo
from ...core.signing import acw_sc_v2, extract_arg1, size_text_to_bytes

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)

HEADERS = {
    "User-Agent": UA,
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://pc.woozooo.com/",
}

MAX_RETRIES = 3
RETRY_BACKOFF = 0.8

#: 页面里的下载参数。三种形态都实测存在（旧版 / 联网版 / 2026-10 改版）。
_RE_DOMAIN = re.compile(r"var\s+domain[12]\s*=\s*'([^']+)'")
_RE_SIGN = re.compile(r"var\s+wp_sign\s*=\s*'([^']*)'")
_RE_AJAXDATA = re.compile(r"var\s+ajaxdata\s*=\s*'([^']*)'")
_RE_IFRAME = re.compile(r'<iframe[^>]+src="([^"]+)"')
_RE_FILE_ID = re.compile(r"'/ajax(?:file|m)?\.php\?file=(\d+)'")
_RE_NAME = re.compile(
    r'<div style="font-size.+?>([^<>].+?)</div>|id="filenajax"[^>]*>([^<>]+)<|'
    r'<title>([^<]+?)\s*-\s*蓝奏云</title>'
)
_RE_SIZE = re.compile(r"(?i)大小\W*([0-9.]+\s*[bkmg]+)")
_RE_CANCELLED = ("取消分享", "文件不存在", "来晚啦")


@dataclass(slots=True)
class _DownloadParams:
    """一次取直链需要的全部参数。"""

    endpoint: str          # 完整 downprocess 地址
    form: dict[str, str]   # 表单
    referer: str           # 页面地址，作 Referer


def _share_key(url: str) -> str:
    text = (url or "").strip().split("?", 1)[0].split("#", 1)[0].rstrip("/")
    key = text.rsplit("/", 1)[-1]
    if not key:
        raise ValueError("无法从链接中解析出分享 ID")
    return key


class LanzouProvider:
    """蓝奏云的 Provider 实现。"""

    name = "lanzou"

    def __init__(self, url: str, password: str = "", *, timeout: float = 30.0) -> None:
        self.share_url = (url or "").strip()
        self.share_key = _share_key(self.share_url)
        self.password = (password or "").strip()
        self.timeout = timeout
        self._info = ShareInfo(share_key=self.share_key, share_url=self.share_url)
        self._client = httpx.Client(
            headers=HEADERS, timeout=timeout, follow_redirects=False
        )

    # ---- 生命周期 ----

    def open(self) -> None:
        return None

    def __enter__(self) -> "LanzouProvider":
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

    def _get_html(self, url: str, referer: str = "") -> str:
        """取页面；遇到反爬中间页就换 Cookie 重放。

        蓝奏云的成本控制是「先回一页 JS 挑战，Cookie 对了才给真页面」，
        所以这里必须能识别出挑战页并重放，否则拿到的永远是挑战页 HTML
        （表现为「找到 0 个文件」，很难看出是被反爬拦了）。
        """
        headers = {"Referer": referer} if referer else {}
        last: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                response = self._client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                last = NetworkError(f"{url} 请求失败：{exc}")
                time.sleep(RETRY_BACKOFF * (attempt + 1))
                continue

            text = response.text or ""
            arg1 = extract_arg1(text)
            if arg1:
                cookie = acw_sc_v2(arg1)
                if cookie:
                    self._client.cookies.set("acw_sc__v2", cookie)
                    continue
                raise PasswordRequiredError("蓝奏云反爬校验失败：arg1 无法解析")
            return text
        raise last or NetworkError(f"{url} 请求失败")

    @staticmethod
    def _looks_cancelled(html: str) -> bool:
        return any(marker in html for marker in _RE_CANCELLED)

    # ---- 文件树 ----

    def list_files(self) -> FileTree:
        html = self._get_html(self.share_url)
        if self._looks_cancelled(html):
            raise ShareExpiredError("蓝奏云：分享已失效或文件已取消分享")

        tree = FileTree(info=self._info)
        tree.info.title = self._pick_name(html) or self._info.title

        # 目录分享：页面里有多条 folderlink，文件列表走 filemoreajax
        if _RE_IFRAME.search(html) is None and self._looks_like_folder(html):
            self._walk_folder(html, tree)
        else:
            size_text = self._pick_size(html)
            tree.files.append(
                RemoteFile(
                    fid=self.share_key,
                    name=self._pick_name(html) or self.share_key,
                    size=size_text_to_bytes(size_text),
                    path=(),
                )
            )

        self._info.file_num = len(tree.files)
        tree.info = self._info
        return tree

    @staticmethod
    def _looks_like_folder(html: str) -> bool:
        return 'id="infos"' in html or "folderlink" in html or "mbxfolder" in html

    def _walk_folder(self, html: str, tree: FileTree) -> None:
        """列目录分享。子目录不加密，文件列表按页给。"""
        form = self._extract_ajax_form(html)
        if not form:
            return
        form["pwd"] = self.password

        for page in range(1, 201):
            form["pg"] = str(page)
            # 目录分享的文件列表接口挂在「分享页的上一级」路径下
            url = self.share_url.rstrip("/").rsplit("/", 1)[0] + "/filemoreajax.php"
            try:
                payload = self._post_form(url, form)
            except NetworkError:
                return
            items = payload.get("text") or []
            if not items:
                return
            tree.folders_scanned += 1
            for item in items:
                tree.files.append(
                    RemoteFile(
                        fid=str(item.get("id") or ""),
                        name=item.get("name_all") or item.get("name") or "",
                        size=size_text_to_bytes(item.get("size") or ""),
                        path=(),
                    )
                )
            time.sleep(1)

    def _post_form(self, url: str, form: dict[str, str], referer: str = "") -> dict:
        headers = {"Referer": referer} if referer else None
        try:
            response = self._client.post(url, data=form, headers=headers)
            text = response.text or ""
        except httpx.HTTPError as exc:
            raise NetworkError(f"{url} 请求失败：{exc}") from exc

        arg1 = extract_arg1(text)
        if arg1:
            cookie = acw_sc_v2(arg1)
            if cookie:
                self._client.cookies.set("acw_sc__v2", cookie)
                response = self._client.post(url, data=form, headers=headers)
                text = response.text or ""
                arg1 = extract_arg1(text)
            if arg1:
                raise NetworkError("蓝奏云反爬校验失败")

        try:
            payload = response.json()
        except ValueError:
            raise NetworkError(f"{url} 返回非 JSON") from None
        code = payload.get("zt")
        if code not in (1, 2, 4):
            raise NetworkError(payload.get("info") or payload.get("inf") or "接口返回失败")
        return payload

    @staticmethod
    def _extract_ajax_form(html: str) -> dict[str, str]:
        """从页面里抠出 filemoreajax 需要的表单参数。

        这些参数藏在 `document.getElementById('rpt')` 之前的那段 JS 里，
        形如 `{ "task":"22", "fid":"...", "sign":"..." }`。
        """
        start = html.find('document.getElementById("rpt")')
        if start < 0:
            start = html.find("document.getElementById('rpt')")
        block = html[:start] if start > 0 else html
        pairs = re.findall(r'"([a-zA-Z_]+)"\s*:\s*"([^"]*)"', block)
        if not pairs:
            pairs = re.findall(r"'([a-zA-Z_]+)'\s*:\s*'([^']*)'", block)
        return {key: value for key, value in pairs}
    # ---- 直链 ----

    def get_direct_link(self, file: RemoteFile):
        """取直链：分享页 → 内页签名 → downprocess → 302 Location。"""
        from ...quark import DirectLink

        params = self._download_params()
        payload = self._post_form(params.endpoint, params.form, referer=params.referer)

        dom = payload.get("dom") or ""
        rel = payload.get("url") or ""
        if not dom or not rel:
            raise ShareExpiredError("蓝奏云：接口没有返回下载地址")

        jump = f"{dom}/file/{rel}"
        target = self._resolve(jump, referer=params.referer)
        return DirectLink(url=target, file=file, via="lanzou", expires_in=0)

    def _download_params(self) -> _DownloadParams:
        """拿到一次取直链要用的 endpoint / 表单 / Referer。"""
        html = self._get_html(self.share_url)
        if self._looks_cancelled(html):
            raise ShareExpiredError("蓝奏云：分享已失效或文件已取消分享")

        referer = self.share_url

        # 需要提取码：页面给一段 down_p 函数，参数藏在 JS 里
        if "pwdload" in html or "passwddiv" in html:
            if not self.password:
                raise PasswordRequiredError("蓝奏云：这个分享需要提取码")
            form = self._extract_ajax_form(html)
            form["p"] = self.password
            endpoint = self.share_url.rstrip("/").rsplit("/", 1)[0] + "/ajaxm.php"
            return _DownloadParams(endpoint=endpoint, form=form, referer=referer)

        # 免密：先看 iframe 指向的内页（新版是 /fn? 带签名）
        match = _RE_IFRAME.search(html)
        if match:
            inner = match.group(1)
            if inner.startswith("/"):
                root = self.share_url.split("/s/")[0].rstrip("/")
                inner = root + inner
            page = self._get_html(inner, referer=referer)
            referer = inner
            params = self._params_from_inner(page)
            if params:
                return params

        # 旧版：页面里直接带 domain1 / wp_sign
        params = self._params_from_inner(html)
        if params:
            return params

        raise NetworkError("蓝奏云：页面结构已变，找不到下载参数")

    def _params_from_inner(self, page: str) -> _DownloadParams | None:
        """从内页里取出 downprocess 的绝对地址与表单。"""
        domain = _RE_DOMAIN.search(page)
        sign = _RE_SIGN.search(page)
        ajax = _RE_AJAXDATA.search(page)
        if not (domain and sign and ajax):
            return None

        endpoint = domain.group(1)
        if endpoint.startswith("/"):
            endpoint = "https:" + endpoint
        referer = self.share_url
        return _DownloadParams(
            endpoint=endpoint,
            form={
                "action": "downprocess",
                "websignkey": ajax.group(1),
                "signs": ajax.group(1),
                "sign": sign.group(1),
                "websign": "2",
                "kd": "1",
                "ves": "1",
            },
            referer=referer,
        )

    def _resolve(self, url: str, referer: str) -> str:
        """走完 /file/xxx 那一步，从 302 的 Location 取真实直链。

        必须 `follow_redirects=False`：跟随之后拿到的是文件流，
        位置信息就没了（实测表现为「直链为空、下载器报 400」）。
        """
        headers = {"Referer": referer, "User-Agent": UA, "Cookie": "down_ip=1"}
        for attempt in range(MAX_RETRIES):
            try:
                response = self._client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                raise NetworkError(f"蓝奏云取直链失败：{exc}") from exc

            location = response.headers.get("location") or ""
            if location:
                return location

            text = response.text or ""
            if self._looks_cancelled(text):
                raise ShareExpiredError("蓝奏云：分享已失效或文件已取消分享")

            arg1 = extract_arg1(text)
            if arg1 and attempt == 0:
                cookie = acw_sc_v2(arg1)
                if cookie:
                    headers["Cookie"] = f"down_ip=1; acw_sc__v2={cookie}"
                    continue
            raise ShareExpiredError(
                f"蓝奏云：未取得直链（HTTP {response.status_code}），可能触发了二次校验"
            )
        raise NetworkError("蓝奏云：取直链重试次数用尽")

    # ---- 页面文本 ----

    @staticmethod
    def _pick_name(html: str) -> str:
        for match in _RE_NAME.finditer(html):
            for group in match.groups():
                if group:
                    return group.strip()
        return ""

    @staticmethod
    def _pick_size(html: str) -> str:
        match = _RE_SIZE.search(html)
        return match.group(1) if match else ""

    def download_headers(self, link) -> dict[str, str]:
        """蓝奏云的 CDN 认 Referer；不带会被 403。"""
        return {"Referer": self.share_url + "/", "User-Agent": UA}

    @property
    def session_token(self) -> str:
        return ""

    def adopt_session(self, token: str) -> None:
        return None