"""AES-ECB helpers used by the innr/Arnoo local device protocol.

The device protocol encrypts JSON bodies with a per-device 16-byte key using
AES-ECB + PKCS7 padding (no IV, no authentication).
"""

from __future__ import annotations

import json

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BLOCK_SIZE = 16


def device_key(key_string: str | None) -> bytes | None:
    """Return the 16-byte AES key for a device.

    The cloud returns ``aesKey`` as a list whose first entry is a hex-ish
    string. The device uses only the first 16 bytes of it, zero-padded when
    shorter.
    """
    if key_string is None:
        return None
    raw = key_string.encode()
    return raw[:BLOCK_SIZE].ljust(BLOCK_SIZE, b"\x00")


def aes_encrypt(plaintext: bytes, key: bytes) -> bytes:
    padder = padding.PKCS7(algorithms.AES.block_size).padder()
    padded = padder.update(plaintext) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def aes_decrypt(ciphertext: bytes, key: bytes) -> bytes:
    decryptor = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = padding.PKCS7(algorithms.AES.block_size).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def encrypt_json(obj: dict, key: bytes | None) -> bytes:
    """Serialize and encrypt a JSON envelope (plaintext when no key)."""
    raw = json.dumps(obj, separators=(",", ":")).encode()
    if key is None:
        return raw
    return aes_encrypt(raw, key)


def decrypt_json(ciphertext: bytes, key: bytes | None) -> dict:
    raw = ciphertext if key is None else aes_decrypt(ciphertext, key)
    return json.loads(raw)
