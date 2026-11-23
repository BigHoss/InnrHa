import json

from innrha.crypto import device_key
from innrha.frame import decode_frame, encode_frame

KEY = device_key("0123456789abcdef")


def test_encode_frame_layout():
    body = json.dumps({"a": 1}).encode()
    packet = encode_frame(body, msg_type=1)
    assert packet[0:2] == b"\x1e\xed"
    assert packet[2:4] == b"\x00\x01"
    assert int.from_bytes(packet[4:8], "big") == len(body)
    assert packet[8:] == body


def test_decode_frame_roundtrip():
    body = b"hello world payload"
    packet = encode_frame(body, msg_type=2)
    msg_type, out = decode_frame(packet)
    assert msg_type == 2
    assert out == body


def test_decode_frame_rejects_bad_magic():
    packet = bytearray(encode_frame(b"x", msg_type=1))
    packet[0] = 0x00
    try:
        decode_frame(bytes(packet))
    except ValueError as exc:
        assert "magic" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_decode_frame_rejects_truncated_header():
    try:
        decode_frame(b"\x1e\xed\x00")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
