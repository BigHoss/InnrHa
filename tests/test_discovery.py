import json

from innrha.discovery import (
    DISCOVERY_PORT,
    STATIC_DISCOVERY_KEY,
    build_discovery_request,
    parse_discovery_response,
)


def test_discovery_request_shape():
    msg = build_discovery_request(user_id="u1")
    assert msg["protocolVer"] == "2.0.0"
    assert msg["service"] == "device"
    assert msg["method"] == "devDiscoveryReq"
    assert msg["srcAddr"] == "0.u1"
    assert "seq" in msg and "tst" in msg
    assert msg["payload"]["localCtrFlag"] == 1


def test_discovery_port_is_6666():
    assert DISCOVERY_PORT == 6666


def test_static_discovery_key_is_padded_to_32_bytes():
    assert len(STATIC_DISCOVERY_KEY) == 32
    assert STATIC_DISCOVERY_KEY.startswith(b"T54uednca587")


def test_parse_discovery_response_extracts_dev_id_and_ip():
    payload = {
        "protocolVer": "2.0.0",
        "service": "device",
        "method": "devDiscoveryResp",
        "payload": {"devId": "dev-9", "ipAddress": "192.168.1.77"},
    }
    dev_id, ip = parse_discovery_response(json.dumps(payload).encode())
    assert dev_id == "dev-9"
    assert ip == "192.168.1.77"


def test_parse_discovery_response_ignores_other_methods():
    payload = {"method": "someOtherResp", "payload": {"devId": "x"}}
    assert parse_discovery_response(json.dumps(payload).encode()) is None
