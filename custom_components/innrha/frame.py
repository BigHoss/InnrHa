"""Wire framing for the innr/Arnoo local TCP device protocol.

Frame layout (all multi-byte integers big-endian):

    magic (2B) = 0x1EED | msg_type (2B, signed) | body_len (4B) | body
"""

from __future__ import annotations

import struct

MAGIC = 0x1EED
HEADER = struct.Struct(">HHI")
HEADER_SIZE = HEADER.size

MSG_LOGIN = 1
MSG_ACTION = 1
MSG_PING = 2


def encode_frame(body: bytes, msg_type: int = MSG_ACTION) -> bytes:
    """Wrap a body in the device protocol frame."""
    return HEADER.pack(MAGIC, msg_type, len(body)) + body


def decode_frame(packet: bytes) -> tuple[int, bytes]:
    """Unwrap a frame into ``(msg_type, body)``."""
    if len(packet) < HEADER_SIZE:
        raise ValueError("frame too short")
    magic, msg_type, body_len = HEADER.unpack(packet[:HEADER_SIZE])
    if magic != MAGIC:
        raise ValueError(f"bad magic 0x{magic:04x}")
    body = packet[HEADER_SIZE : HEADER_SIZE + body_len]
    if len(body) != body_len:
        raise ValueError("frame body truncated")
    return msg_type, body
