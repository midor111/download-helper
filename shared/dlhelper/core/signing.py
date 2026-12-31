from __future__ import annotations
import base64
import re
AES_MODE = "AES/ECB/PKCS5Padding"
_CIPHER_KEY_FJ = "YbQHZqK/PdQql2+7ATcPQHREAxt0Hn0Ob9v317QirZM="
_CIPHER_KEY_IZ = "1uQFS3sNeHd/bCrmrQpflXREAxt0Hn0Ob9v317QirZM="
_AES_KEYS: dict[str, str] = {}
def _unwrap_key(encrypted_b64: str) -> str:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    raw = AES.new(AES_MODE.encode()[:16], AES.MODE_ECB).decrypt(
        base64.b64decode(encrypted_b64)
    )
    return unpad(raw, AES.block_size).decode()
def _key(which: str) -> str:
    if which not in _AES_KEYS:
        source = _CIPHER_KEY_IZ if which == "iz" else _CIPHER_KEY_FJ
        _AES_KEYS[which] = _unwrap_key(source)
    return _AES_KEYS[which]
def sign_hex(source: str, *, which: str = "fj") -> str:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    cipher = AES.new(_key(which).encode()[:16], AES.MODE_ECB)
    return cipher.encrypt(pad(source.encode(), AES.block_size)).hex()
def sign_hex_iz(source: str) -> str:
    return sign_hex(source, which="iz")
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
