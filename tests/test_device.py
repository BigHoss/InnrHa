import json

from innrha.crypto import device_key
from innrha.device import DeviceClient, build_login_message, build_set_attr_message

KEY = device_key("0123456789abcdef")


def test_login_message_shape():
    msg = build_login_message(user_id="u1", device_id="d1", password="p1", seq="123456789")
    assert msg["seq"] == "123456789"
    assert msg["srcAddr"] == "u1"
    assert msg["deviceId"] == "d1"
    assert msg["payload"] == {"userId": "u1", "password": "p1"}


def test_set_attr_message_shape():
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
    assert msg["ascNumber"] == 5
    assert msg["attr"] == {"OnOff": 1, "Dimming": 40}
    assert msg["simpleVersion"] == "1.0.0"


def test_get_attr_message_uses_get_method():
    from innrha.device import build_get_attr_message

    msg = build_get_attr_message(
        user_id="u1", device_id="d1", password="p1", asc_number=2, seq="ha9300002"
    )
    assert msg["method"] == "getDevAttrReq"
    assert msg["service"] == "device"


def test_attr_helpers_convert_brightness_and_rgbw():
    from innrha.device import rgbw_to_tuple, tuple_to_rgbw

    assert tuple_to_rgbw((255, 128, 0, 32)) == (255 << 24) | (128 << 16) | (0 << 8) | 32
    assert rgbw_to_tuple((255 << 24) | (128 << 16) | (0 << 8) | 32) == (255, 128, 0, 32)


def test_device_client_login_and_setattr_over_fake_socket():
    """Drive the client against a loopback server that mimics the bulb."""
    import socket
    import threading

    from innrha.crypto import aes_encrypt
    from innrha.frame import HEADER, MAGIC, encode_frame
    from innrha.frame import MSG_ACTION

    received = []

    def server(sock: socket.socket):
        conn, _ = sock.accept()
        for _ in range(2):
            header = b""
            while len(header) < 8:
                chunk = conn.recv(8 - len(header))
                if not chunk:
                    return
                header += chunk
            magic, msg_type, body_len = HEADER.unpack(header)
            body = b""
            while len(body) < body_len:
                body += conn.recv(body_len - len(body))
            received.append((msg_type, json.loads(aes_decrypt_local(body))))
            if len(received) == 1:
                ack = {"ack": {"code": 200}, "payload": {"ascNumber": 41}}
                conn.sendall(
                    encode_frame(aes_encrypt(json.dumps(ack).encode(), KEY), MSG_ACTION)
                )
        conn.close()

    def aes_decrypt_local(ciphertext: bytes) -> bytes:
        from innrha.crypto import aes_decrypt

        return aes_decrypt(ciphertext, KEY)

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    port = sock.getsockname()[1]
    thread = threading.Thread(target=server, args=(sock,), daemon=True)
    thread.start()

    client = DeviceClient(
        ip_address="127.0.0.1",
        port=port,
        device_id="d1",
        user_id="u1",
        password="p1",
        aes_key=KEY,
    )
    client.connect()
    assert client.online is True
    assert client.asc_number == 42

    client.set_attr({"OnOff": 1, "Dimming": 60})
    thread.join(timeout=3)
    sock.close()

    assert received, "server received no frame"
    login_msg = received[0][1]
    assert login_msg["deviceId"] == "d1"
    assert login_msg["payload"]["password"] == "p1"

    set_msg = received[1][1]
    assert received[1][0] == 1
    assert set_msg["method"] == "setDevAttrReq"
    assert set_msg["attr"] == {"OnOff": 1, "Dimming": 60}
    assert set_msg["ascNumber"] == 42
