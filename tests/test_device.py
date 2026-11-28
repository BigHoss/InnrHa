import json
import socket
import threading
import time

from innrha.crypto import decrypt_json, device_key, encrypt_json
from innrha.device import (
    KEEPALIVE_INTERVAL,
    DeviceClient,
    build_get_attr_message,
    build_login_message,
    build_set_attr_message,
    rgbw_to_tuple,
    tuple_to_rgbw,
)
from innrha.frame import HEADER, MSG_ACTION, MSG_LOGIN, decode_frame, encode_frame

KEY = device_key("0123456789abcdef")


def test_login_message_shape():
    msg = build_login_message(user_id="u1", device_id="d1", password="p1", seq="123456789")
    assert msg["service"] == "device"
    assert msg["method"] == "loginReq"
    assert msg["seq"] == "123456789"
    assert msg["srcAddr"] == "u1"
    assert msg["deviceId"] == "d1"
    assert msg["payload"]["userId"] == "u1"
    assert msg["payload"]["password"] == "p1"
    assert "timestamp" in msg["payload"]


def test_set_attr_message_puts_action_fields_in_payload():
    msg = build_set_attr_message(
        user_id="u1",
        device_id="d1",
        password="p1",
        asc_number=5,
        attr={"OnOff": 1, "Dimming": 40},
        seq="ha9300001",
        simple_version="1.0.0",
    )
    assert msg["method"] == "setDevAttrReq"
    assert msg["service"] == "device"
    assert msg["deviceId"] == "d1"
    assert msg["password"] == "p1"
    assert msg["simpleVersion"] == "1.0.0"
    assert "ascNumber" not in msg and "attr" not in msg
    assert msg["payload"] == {
        "userId": "u1",
        "password": "p1",
        "ascNumber": 5,
        "attr": {"OnOff": 1, "Dimming": 40},
    }


def test_get_attr_defaults_to_state_attrs():
    msg = build_get_attr_message(user_id="u1", device_id="d1", password="p1", asc_number=2, seq="ha9300002")
    assert msg["method"] == "getDevAttrReq"
    assert msg["payload"]["attr"] == ["OnOff", "Dimming", "RGBW", "CCT"]


def test_attr_helpers_convert_brightness_and_rgbw():
    assert tuple_to_rgbw((255, 128, 0, 32)) == (255 << 24) | (128 << 16) | (0 << 8) | 32
    assert rgbw_to_tuple((255 << 24) | (128 << 16) | (0 << 8) | 32) == (255, 128, 0, 32)


def test_seq_is_always_nine_characters_and_unique():
    client = _offline_client()
    client._seq = 99998
    seqs = [client._next_seq() for _ in range(3)]
    assert all(len(s) == 9 for s in seqs)
    assert len(set(seqs)) == 3


class _RecordingSocket:
    def __init__(self):
        self.sent = []

    def sendall(self, data):
        self.sent.append(data)


def test_keepalive_sends_get_attr_only_when_idle():
    client = _offline_client()
    client.sock = _RecordingSocket()

    client._last_tx = time.monotonic()
    client._keepalive_if_due()
    assert client.sock.sent == []

    client._last_tx = time.monotonic() - KEEPALIVE_INTERVAL - 1
    client._keepalive_if_due()
    assert len(client.sock.sent) == 1
    _, body = decode_frame(client.sock.sent[0])
    assert decrypt_json(body, KEY)["method"] == "getDevAttrReq"


def test_connect_without_ip_returns_false():
    assert _offline_client().connect() is False


def test_device_client_login_and_setattr_over_fake_socket():
    """Drive the client against a loopback server that mimics the bulb."""
    received = []
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def recv_exact(conn, n):
        data = b""
        while len(data) < n:
            chunk = conn.recv(n - len(data))
            if not chunk:
                raise ConnectionError("closed")
            data += chunk
        return data

    def server():
        conn, _ = listener.accept()
        with conn:
            try:
                for _ in range(2):
                    _, msg_type, body_len = HEADER.unpack(recv_exact(conn, HEADER.size))
                    msg = decrypt_json(recv_exact(conn, body_len), KEY)
                    received.append((msg_type, msg))
                    if msg["method"] == "loginReq":
                        reply = {
                            "service": "device",
                            "method": "loginResp",
                            "seq": msg["seq"],
                            "srcAddr": "4.d1",
                            "ack": {"code": 200, "desc": "Success"},
                            "payload": {"ascNumber": 41},
                        }
                        conn.sendall(encode_frame(encrypt_json(reply, KEY), MSG_ACTION))
            except ConnectionError:
                pass

    thread = threading.Thread(target=server, daemon=True)
    thread.start()

    client = DeviceClient(
        ip_address="127.0.0.1",
        port=port,
        device_id="d1",
        user_id="u1",
        password="p1",
        aes_key=KEY,
        timeout=3,
    )
    assert client.connect() is True
    assert client.online is True
    assert client.asc_number == 41

    client.set_attr({"OnOff": 1, "Dimming": 60})
    thread.join(timeout=3)
    listener.close()
    client.close()

    assert len(received) == 2
    login_type, login_msg = received[0]
    assert login_type == MSG_LOGIN
    assert login_msg["method"] == "loginReq"
    assert login_msg["payload"]["password"] == "p1"

    set_type, set_msg = received[1]
    assert set_type == MSG_ACTION
    assert set_msg["method"] == "setDevAttrReq"
    assert set_msg["payload"]["ascNumber"] == 41
    assert set_msg["payload"]["attr"] == {"OnOff": 1, "Dimming": 60}


def _offline_client() -> DeviceClient:
    return DeviceClient(
        ip_address="",
        device_id="d1",
        user_id="u1",
        password="p1",
        aes_key=KEY,
    )
