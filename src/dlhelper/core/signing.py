"""网盘接口用到的小工具：AES 签名、acw_sc__v2 反爬 Cookie、体积文本换算。

这些不是「随手写的加密」，每条都是从实测过的开源实现里对齐来的常量与步骤，
换掉任何一个都会让对应网盘直接返回错误（见 docs/decisions-netdisks.md）。

来源（2026-12-11 抓源码核对）：
- 蓝奏云优享 / 小飞机盘：AES/ECB/PKCS5Padding，密钥是 Base64 原文再解一层
- 蓝奏云：`acw_sc__v2` 由反爬中间页里的 `var arg1='...'` 重排异或得到
"""

from __future__ import annotations

import base64
import re

# ---------------------------------------------------------------------------
# AES（蓝奏云优享 / 小飞机盘）
# ---------------------------------------------------------------------------

AES_MODE = "AES/ECB/PKCS5Padding"

#: 两家的差异只在这两个 Base64 串上，其余接口路径与参数名完全同构。
#: 解开后才是真正的 AES 密钥，长度 16 字节。
_CIPHER_KEY_FJ = "YbQHZqK/PdQql2+7ATcPQHREAxt0Hn0Ob9v317QirZM="
_CIPHER_KEY_IZ = "1uQFS3sNeHd/bCrmrQpflXREAxt0Hn0Ob9v317QirZM="

_AES_KEYS: dict[str, str] = {}


def _unwrap_key(encrypted_b64: str) -> str:
    """把 Base64 密文用 AES_MODE 解开，得到真正用来签名的密钥。"""
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad

    raw = AES.new(AES_MODE.encode()[:16], AES.MODE_ECB).decrypt(
        base64.b64decode(encrypted_b64)
    )
    return unpad(raw, AES.block_size).decode()


def _key(which: str) -> str:
    """惰性解密钥。

    刻意不在模块导入时算：pycryptodome 缺失或密钥串写错时，
    失败要发生「真正用到签名的那个网盘」上，而不是让整个 dlhelper 起不来。
    """
    if which not in _AES_KEYS:
        source = _CIPHER_KEY_IZ if which == "iz" else _CIPHER_KEY_FJ
        _AES_KEYS[which] = _unwrap_key(source)
    return _AES_KEYS[which]


def sign_hex(source: str, *, which: str = "fj") -> str:
    """明文 → AES/ECB → 十六进制。

    `which="iz"` 是蓝奏云优享，`"fj"` 是小飞机盘。两家除了密钥完全一样，
    所以共用一份实现，差异只在调用方传哪个键。
    """
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad

    cipher = AES.new(_key(which).encode()[:16], AES.MODE_ECB)
    return cipher.encrypt(pad(source.encode(), AES.block_size)).hex()


def sign_hex_iz(source: str) -> str:
    """蓝奏云优享的签名。"""
    return sign_hex(source, which="iz")


# ---------------------------------------------------------------------------
# acw_sc__v2（蓝奏云反爬）
# ---------------------------------------------------------------------------

#: 位置映射表与掩码。这两张表就是算法本身的全部，顺序不能换。
_ACW_POS = [
    15, 35, 29, 24, 33, 16, 1, 38, 10, 9, 19, 31, 40, 27, 22, 23, 25,
    13, 6, 11, 39, 18, 20, 8, 14, 21, 32, 26, 2, 30, 7, 4, 17, 5, 3,
    28, 34, 37, 12, 36,
]
_ACW_MASK = "3000176000856006061501533003690027800375"

ARG1_PATTERN = re.compile(r"arg1='([^']+)'")


def acw_sc_v2(arg1: str) -> str:
    """把页面里的 `var arg1='...'` 变成 `acw_sc__v2` Cookie 值。

    1. 按 `_ACW_POS` 重排 40 个字符
    2. 与 `_ACW_MASK` 逐字节异或
    3. 输出小写十六进制
    """
    if not arg1:
        return ""

    shuffled = [""] * len(_ACW_POS)
    for index, char in enumerate(arg1[: len(_ACW_POS)]):
        for slot, want in enumerate(_ACW_POS):
            if want == index + 1:
                shuffled[slot] = char
                break

    joined = "".join(shuffled)
    out: list[str] = []
    for start in range(0, min(len(joined), len(_ACW_MASK)), 2):
        pair, mask = joined[start : start + 2], _ACW_MASK[start : start + 2]
        if len(pair) < 2 or len(mask) < 2:
            break
        try:
            out.append(f"{int(pair, 16) ^ int(mask, 16):02x}")
        except ValueError:
            break
    return "".join(out)


def extract_arg1(html: str) -> str:
    """从反爬中间页里取出 arg1 明文；没有就返回空串。"""
    if not html:
        return ""
    match = ARG1_PATTERN.search(html)
    return match.group(1) if match else ""


# ---------------------------------------------------------------------------
# 体积文本
# ---------------------------------------------------------------------------

_SIZE_UNITS = {
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "m": 1024 ** 2,
    "mb": 1024 ** 2,
    "g": 1024 ** 3,
    "gb": 1024 ** 3,
    "t": 1024 ** 4,
    "tb": 1024 ** 4,
}

_SIZE_PATTERN = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]+)")


def size_text_to_bytes(text: str) -> int:
    """把 `49.8 M` / `1.2GB` 这类文本换算成字节。

    蓝奏云的列表接口只给这个形态的字符串（不给数字），
    而界面与账本都要字节数，所以统一在这里换。
    """
    if not text:
        return 0
    lowered = str(text).strip().lower()
    if lowered.isdigit():
        return int(lowered)
    match = _SIZE_PATTERN.search(lowered)
    if not match:
        return 0
    factor = _SIZE_UNITS.get(match.group(2))
    if factor is None:
        return 0
    try:
        return int(float(match.group(1)) * factor)
    except ValueError:
        return 0
