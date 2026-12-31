from __future__ import annotations

# ---- 纯 Python AES-128/ECB（替代 pycryptodome，Windows 与 Android 共用）----
import base64
import re
AES_MODE = "AES/ECB/PKCS5Padding"
_CIPHER_KEY_FJ = "YbQHZqK/PdQql2+7ATcPQHREAxt0Hn0Ob9v317QirZM="
_CIPHER_KEY_IZ = "1uQFS3sNeHd/bCrmrQpflXREAxt0Hn0Ob9v317QirZM="
_AES_KEYS: dict[str, str] = {}
def _unwrap_key(encrypted_b64: str) -> str:
    return decrypt_ecb(AES_MODE.encode()[:16], base64.b64decode(encrypted_b64)).decode()
def _key(which: str) -> str:
    if which not in _AES_KEYS:
        source = _CIPHER_KEY_IZ if which == "iz" else _CIPHER_KEY_FJ
        _AES_KEYS[which] = _unwrap_key(source)
    return _AES_KEYS[which]
def sign_hex(source: str, *, which: str = "fj") -> str:
    return encrypt_ecb(_key(which).encode()[:16], source.encode()).hex()
def sign_hex_iz(source: str) -> str:
    return sign_hex(source, which="iz")
_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76"
    "ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d83115"
    "04c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f84"
    "53d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa8"
    "51a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d1973"
    "60814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479"
    "e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a"
    "703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df"
    "8ca1890dbfe6426841992d0fb054bb16"
)
_INV = bytes(_SBOX.index(i) for i in range(256))
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _mul(a: int, b: int) -> int:
    p = 0
    while b:
        if b & 1:
            p ^= a
        a <<= 1
        if a & 0x100:
            a ^= 0x11B
        b >>= 1
    return p


_MUL2 = [_mul(i, 2) for i in range(256)]
_MUL3 = [_mul(i, 3) for i in range(256)]
_MUL9 = [_mul(i, 9) for i in range(256)]
_MUL11 = [_mul(i, 11) for i in range(256)]
_MUL13 = [_mul(i, 13) for i in range(256)]
_MUL14 = [_mul(i, 14) for i in range(256)]


def _expand_key(key: bytes) -> list[list[int]]:
    if len(key) != 16:
        raise ValueError("AES-128 需要 16 字节密钥")
    w = [list(key[i : i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 44):
        temp = list(w[i - 1])
        if i % 4 == 0:
            temp = [_SBOX[b] for b in temp[1:] + temp[:1]]
            temp[0] ^= _RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ temp[j] for j in range(4)])
    return [sum(w[r * 4 : r * 4 + 4], []) for r in range(11)]


def _add(state: list[int], rk: list[int]) -> None:
    for i in range(16):
        state[i] ^= rk[i]


def _shift_rows(s: list[int], inverse: bool = False) -> None:
    for row in range(1, 4):
        vals = [s[row + 4 * col] for col in range(4)]
        vals = vals[-row:] + vals[:-row] if inverse else vals[row:] + vals[:row]
        for col in range(4):
            s[row + 4 * col] = vals[col]


def _mix(s: list[int], inverse: bool = False) -> None:
    for col in range(4):
        i = col * 4
        a, b, c, d = s[i], s[i + 1], s[i + 2], s[i + 3]
        if inverse:
            s[i] = _MUL14[a] ^ _MUL11[b] ^ _MUL13[c] ^ _MUL9[d]
            s[i + 1] = _MUL9[a] ^ _MUL14[b] ^ _MUL11[c] ^ _MUL13[d]
            s[i + 2] = _MUL13[a] ^ _MUL9[b] ^ _MUL14[c] ^ _MUL11[d]
            s[i + 3] = _MUL11[a] ^ _MUL13[b] ^ _MUL9[c] ^ _MUL14[d]
        else:
            s[i] = _MUL2[a] ^ _MUL3[b] ^ c ^ d
            s[i + 1] = a ^ _MUL2[b] ^ _MUL3[c] ^ d
            s[i + 2] = a ^ b ^ _MUL2[c] ^ _MUL3[d]
            s[i + 3] = _MUL3[a] ^ b ^ c ^ _MUL2[d]


def encrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("AES 块必须是 16 字节")
    rks = _expand_key(key)
    s = list(block)
    _add(s, rks[0])
    for r in range(1, 10):
        s = [_SBOX[b] for b in s]
        _shift_rows(s)
        _mix(s)
        _add(s, rks[r])
    s = [_SBOX[b] for b in s]
    _shift_rows(s)
    _add(s, rks[10])
    return bytes(s)


def decrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("AES 块必须是 16 字节")
    rks = _expand_key(key)
    s = list(block)
    _add(s, rks[10])
    for r in range(9, 0, -1):
        _shift_rows(s, inverse=True)
        s = [_INV[b] for b in s]
        _add(s, rks[r])
        _mix(s, inverse=True)
    _shift_rows(s, inverse=True)
    s = bytes(_INV[b] for b in s)
    return bytes(x ^ y for x, y in zip(s, rks[0]))


def pad(data: bytes, block_size: int = 16) -> bytes:
    n = block_size - len(data) % block_size
    return data + bytes([n]) * n


def unpad(data: bytes, block_size: int = 16) -> bytes:
    if not data or len(data) % block_size or not 1 <= data[-1] <= block_size:
        raise ValueError("PKCS7 填充无效")
    n = data[-1]
    if data[-n:] != bytes([n]) * n:
        raise ValueError("PKCS7 填充无效")
    return data[:-n]


def encrypt_ecb(key: bytes, data: bytes) -> bytes:
    data = pad(data)
    return b"".join(encrypt_block(key, data[i : i + 16]) for i in range(0, len(data), 16))


def decrypt_ecb(key: bytes, data: bytes) -> bytes:
    if not data or len(data) % 16:
        raise ValueError("密文长度必须是 16 的倍数")
    raw = b"".join(decrypt_block(key, data[i : i + 16]) for i in range(0, len(data), 16))
    return unpad(raw)

_ACW_POS = [
    15, 35, 29, 24, 33, 16, 1, 38, 10, 9, 19, 31, 40, 27, 22, 23, 25,
    13, 6, 11, 39, 18, 20, 8, 14, 21, 32, 26, 2, 30, 7, 4, 17, 5, 3,
    28, 34, 37, 12, 36,
]
_ACW_MASK = "3000176000856006061501533003690027800375"
ARG1_PATTERN = re.compile(r"arg1='([^']+)'")
def acw_sc_v2(arg1: str) -> str:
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
    if not html:
        return ""
    match = ARG1_PATTERN.search(html)
    return match.group(1) if match else ""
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
