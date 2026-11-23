import json

import pytest

from innrha.crypto import aes_decrypt, aes_encrypt, device_key


def test_encrypt_decrypt_roundtrip():
    key = device_key("0123456789abcdef")
    plain = json.dumps({"method": "setDevAttrReq"}).encode()
    assert aes_decrypt(aes_encrypt(plain, key), key) == plain


def test_encrypt_produces_pkcs7_block_multiple():
    key = device_key("0123456789abcdef")
    out = aes_encrypt(b"x", key)
    assert len(out) % 16 == 0
    assert len(out) == 16  # one padded block


def test_decrypt_rejects_garbage():
    key = device_key("0123456789abcdef")
    with pytest.raises(Exception):
        aes_decrypt(b"not-a-block-of-16b", key)


def test_device_key_pads_short_key_to_16_bytes():
    assert device_key("abc") == b"abc" + b"\x00" * 13


def test_device_key_truncates_long_key_to_16_bytes():
    assert device_key("a" * 32) == b"a" * 16


def test_device_key_from_none_is_none():
    assert device_key(None) is None
