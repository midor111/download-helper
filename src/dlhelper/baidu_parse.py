"""百度分享的纯解析工具：链接、提取码、seckey、surl。

从 baidu.py 拆出来，保持单文件在 20KB 以内（项目约定）。
这里只放纯函数与轻量数据类，不碰网络。
"""

from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass

from .models import RemoteFile

# 分享链接里的 surl 必须以 1 开头，否则 wxlist 返回 errno=2
SURL_PATTERN = re.compile(r"(?:pan\.baidu\.com/s/|/wap/init[^\s]*?surl=)(1[A-Za-z0-9_\-]+)")
# 提取码：?pwd=xxxx 或 提取码：xxxx
PWD_IN_URL = re.compile(r"[?&]pwd=([A-Za-z0-9]{4})")
# /disk/home 页面里 sign1/sign3/timestamp 的抽取式（照 BaiduPCS-Go 的 parse.go）
_SIGN_INFO_RE = re.compile(
    r'"sign1":"(.*?)"[\s\S]*"sign3":"(.*?)","timestamp":(\d*?),'
)

# 匿名 Cookie 需要浏览器 UA；netdisk 系 UA 用于接口签名校验
import time as _time

RETRY_BACKOFF = 0.8


def urlquote(value: str) -> str:
    """请求体里的参数编码（百度要求严格转义）。"""
    from urllib.parse import quote

    return quote(value, safe="")


def retry_sleep(attempt: int) -> None:
    """重试退避；单独抽出来便于测试时打桩。"""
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
    """一条可用直链，字段与 quark.DirectLink 对齐。"""

    url: str
    file: RemoteFile
    via: str              # sharedownload / dlink
    expires_in: int = 0

    @property
    def is_public(self) -> bool:
        """百度直链始终要带 UA（LogStatistic），不存在完全免鉴权的公开地址。"""
        return False


@dataclass(slots=True)
class ShareRef:
    """从链接或文本里解析出的分享引用。"""

    surl: str
    password: str = ""

    @property
    def url(self) -> str:
        return f"https://pan.baidu.com/s/{self.surl}"


def parse_share_link(url_or_text: str) -> ShareRef:
    """从分享链接/粘贴文本里取出 surl 与提取码。

    surl 保留开头的 1（wxlist 需要），不是只取 1 后面那截。
    """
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
    """把 wxlist 返回的 seckey 还原成 randsk。

    百度用的是 base64url 变体：- ~ _ 分别对应 + = /，
    直接当标准 base64 解会解出错值，sharedownload 随后回 errno=118。
    """
    if not seckey:
        return ""
    return seckey.replace("-", "+").replace("~", "=").replace("_", "/")


def split_surl(surl: str) -> tuple[str, str, str]:
    """解析 surl：普通形式直接用；"2" 开头的长链里 base64 存着 uk 与 shareid。"""
    if surl[:1] != "2":
        return surl, "", ""
    try:
        raw = base64.b64decode(surl[1:]).decode("utf-8", "replace")
        uk, share_id = raw.split("&", 1)
        return "", uk, share_id
    except Exception:
        return surl, "", ""

def _sign2(key: str, data: str) -> str:
    """BaiduPCS-Go 的 Sign2(sign3, sign1)：本质是 RC4 后做 Base64。

    照 baidupcs/netdisksign/sign2.go 逐行等价移植：
    以 sign3 为密钥循环填满 256 字节 S 盒，再用 sign1 做异或流。
    """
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
