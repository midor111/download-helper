from __future__ import annotations
import base64
import hashlib
import re
from dataclasses import dataclass
from dlhelper.models import RemoteFile
SURL_PATTERN = re.compile(r"(?:pan\.baidu\.com/s/|/wap/init[^\s]*?surl=)(1[A-Za-z0-9_\-]+)")
PWD_IN_URL = re.compile(r"[?&]pwd=([A-Za-z0-9]{4})")
_SIGN_INFO_RE = re.compile(
    r'"sign1":"(.*?)"[\s\S]*"sign3":"(.*?)","timestamp":(\d*?),'
)
import time as _time
RETRY_BACKOFF = 0.8
def urlquote(value: str) -> str:
    from urllib.parse import quote
    return quote(value, safe="")
def retry_sleep(attempt: int) -> None:
    _time.sleep(RETRY_BACKOFF * (attempt + 1))
DOWNLOAD_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/110.0.0.0 Safari/537.36 Edg/110.0.1587.69"
)
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PWD_IN_TEXT = re.compile(
    r"(?:提取码|提取碼|访问码|訪問碼|密码|密碼|pwd)\s*[:：=]?\s*([A-Za-z0-9]{4})(?![A-Za-z0-9])"
)
@dataclass(slots=True)
class DirectLink:
    url: str
    file: RemoteFile
    via: str              # sharedownload / dlink
    expires_in: int = 0
    @property
    def is_public(self) -> bool:
        return False
@dataclass(slots=True)
class ShareRef:
    surl: str
    password: str = ""
    @property
    def url(self) -> str:
        return f"https://pan.baidu.com/s/{self.surl}"
def parse_share_link(url_or_text: str) -> ShareRef:
    text = (url_or_text or "").strip()
    if not text:
        raise ValueError("分享链接为空")
    match = SURL_PATTERN.search(text)
    if not match:
        raise ValueError("没有找到百度网盘分享链接（应形如 https://pan.baidu.com/s/1xxxx）")
    surl = match.group(1)
    pwd = ""
    in_url = PWD_IN_URL.search(text)
    if in_url:
        pwd = in_url.group(1)
    else:
        in_text = PWD_IN_TEXT.search(text)
        if in_text:
            pwd = in_text.group(1)
    return ShareRef(surl=surl, password=pwd)
def decode_seckey(seckey: str) -> str:
    if not seckey:
        return ""
    return seckey.replace("-", "+").replace("~", "=").replace("_", "/")
def split_surl(surl: str) -> tuple[str, str, str]:
    if surl[:1] != "2":
        return surl, "", ""
    try:
        raw = base64.b64decode(surl[1:]).decode("utf-8", "replace")
        uk, share_id = raw.split("&", 1)
        return "", uk, share_id
    except Exception:
        return surl, "", ""
def _sign2(key: str, data: str) -> str:
    if not key:
        return ""
    s = list(range(256))
    klen = len(key)
    for q in range(256):
        s[q] = ord(key[q % klen])
    p = list(range(256))
    u = 0
    for q in range(256):
        u = (u + p[q] + s[q]) % 256
        p[q], p[u] = p[u], p[q]
    out = bytearray(len(data))
    i = 0
    u = 0
    for q, ch in enumerate(data):
        i = (i + 1) % 256
        u = (u + p[i]) % 256
        p[i], p[u] = p[u], p[i]
        k = p[(p[i] + p[u]) % 256]
        out[q] = (ord(ch) ^ k) & 0xFF
    return base64.b64encode(bytes(out)).decode("ascii")
