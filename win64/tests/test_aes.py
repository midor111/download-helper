"""core/signing.py 内纯 Python AES-128/ECB 的固定向量；签名结果必须与原来的 pycryptodome 逐字节一致。"""

from __future__ import annotations

import pytest

from dlhelper.core import signing as aes
from dlhelper.core import signing


def test_fips197_aes128_block_vectors():
    key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plain = bytes.fromhex("00112233445566778899aabbccddeeff")
    cipher = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
    assert aes.encrypt_block(key, plain) == cipher
    assert aes.decrypt_block(key, cipher) == plain


def test_ecb_padding_round_trip_and_bad_padding():
    key = b"0123456789abcdef"
    for size in (0, 1, 15, 16, 17, 31, 32, 100):
        data = bytes(range(size))
        enc = aes.encrypt_ecb(key, data)
        assert len(enc) % 16 == 0 and len(enc) > len(data)
        assert aes.decrypt_ecb(key, enc) == data
    with pytest.raises(ValueError):
        aes.decrypt_ecb(key, b"short")
    with pytest.raises(ValueError):
        aes.unpad(b"\x00" * 16)
    with pytest.raises(ValueError):
        aes.encrypt_block(b"tooshort", b"0" * 16)


def test_signing_vectors_match_pycryptodome_baseline():
    assert signing._key("fj") == "dingHao-disk-app"
    assert signing._key("iz") == "lanZouY-disk-app"
    assert signing.sign_hex("abc") == "035bec2336ec4d25df3ec9fae00ac018"
    assert signing.sign_hex_iz("abc") == "8c529a61b9fb05ef515beec18a6cce01"
    assert signing.sign_hex("146731|12345") == "e559e1f5c4240e781990fbfb01b34b8a"
    assert signing.sign_hex_iz("146731|12345") == "915f9bcc0a2e80a4eee085e944e53cb0"
    assert signing.sign_hex("dingHao-disk-app") == "0dee7e91add2291490e6c229fb07c2e129de3c08240dc9ceab77f7f656cbba23"
    assert signing.sign_hex_iz("dingHao-disk-app") == "094b9d725fec163f893bcf443f9331d00a86677da90f642448d348fb3f6cf68a"
    assert signing.sign_hex("") == "29de3c08240dc9ceab77f7f656cbba23"
    assert signing.sign_hex_iz("") == "0a86677da90f642448d348fb3f6cf68a"
