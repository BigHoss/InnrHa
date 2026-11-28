import json
import socket
import threading

from innrha.crypto import aes_decrypt, aes_encrypt
from innrha.discovery import (
    DISCOVERY_PORT,
    STATIC_DISCOVERY_KEY,
    Discoverer,
    build_discovery_request,
    encode_discovery_request,
    parse_discovery_response,
    subnet_hosts,
)


def test_discovery_request_shape():
    msg = build_discovery_request(user_id="u1")
    assert msg["protocolVer"] == "2.0.0"
    assert msg["service"] == "device"
    assert msg["method"] == "devDiscoveryReq"
    assert msg["srcAddr"] == "0.u1"
    assert "seq" in msg and "tst" in msg
    assert msg["payload"]["localCtrFlag"] == 1


def test_discovery_request_is_encrypted_with_static_key():
    msg = build_discovery_request(user_id="u1")
    wire = encode_discovery_request(msg)
    assert wire != json.dumps(msg).encode()
    assert json.loads(aes_decrypt(wire, STATIC_DISCOVERY_KEY))["method"] == "devDiscoveryReq"


def test_discovery_port_is_6666():
    assert DISCOVERY_PORT == 6666


def test_static_discovery_key_is_padded_to_32_bytes():
    assert len(STATIC_DISCOVERY_KEY) == 32
    assert STATIC_DISCOVERY_KEY.startswith(b"T54uednca587")


def test_parse_discovery_response_extracts_dev_id_and_ip():
    reply = {
        "protocolVer": "2.0.0",
        "service": "device",
        "method": "devDiscoveryResp",
        "payload": {"devId": "dev-9", "ip": "192.168.1.77", "conMode": 1, "lanMode": 1},
    }
    wire = aes_encrypt(json.dumps(reply).encode(), STATIC_DISCOVERY_KEY)
    assert parse_discovery_response(wire) == ("dev-9", "192.168.1.77")


def test_parse_discovery_response_accepts_plaintext_reply():
    reply = {"method": "devDiscoveryResp", "payload": {"devId": "dev-9", "ip": "10.0.0.5"}}
    assert parse_discovery_response(json.dumps(reply).encode()) == ("dev-9", "10.0.0.5")


def test_parse_discovery_response_ignores_our_own_request():
    request = build_discovery_request(user_id="u1")
    assert parse_discovery_response(encode_discovery_request(request)) is None


def test_parse_discovery_response_ignores_other_methods():
    payload = {"method": "someOtherResp", "payload": {"devId": "x"}}
    assert parse_discovery_response(json.dumps(payload).encode()) is None


def test_subnet_hosts_covers_slash_24_without_self():
    hosts = subnet_hosts("10.0.0.170")
    assert len(hosts) == 253
    assert "10.0.0.170" not in hosts
    assert "10.0.0.1" in hosts and "10.0.0.254" in hosts


def test_discoverer_gets_reply_from_unicast_host():
    bulb = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    bulb.bind(("127.0.0.1", 0))
    bulb.settimeout(0.3)
    port = bulb.getsockname()[1]
    stop = threading.Event()

    reply = {
        "service": "device",
        "method": "devDiscoveryResp",
        "seq": "1",
        "srcAddr": "0.u1",
        "ack": {"code": 200},
        "payload": {"devId": "dev-9", "ip": "127.0.0.1", "conMode": 1, "lanMode": 1},
    }
    body = aes_encrypt(json.dumps(reply).encode(), STATIC_DISCOVERY_KEY)

    def serve():
        while not stop.is_set():
            try:
                _, addr = bulb.recvfrom(65535)
            except OSError:
                continue
            bulb.sendto(body, addr)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        found = Discoverer("u1", timeout=1.5, interval=0.2, hosts=["127.0.0.1"], port=port).run()
    finally:
        stop.set()
        thread.join(timeout=1)
        bulb.close()

    assert found == {"dev-9": "127.0.0.1"}
