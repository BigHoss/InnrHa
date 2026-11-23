"""UDP discovery for innr/Arnoo WiFi bulbs (broadcast port 6666).

The bulb answers a ``devDiscoveryReq`` broadcast with ``devDiscoveryResp``
carrying its device id. Payloads may be plaintext JSON or AES-encrypted with
the platform's static key, so both are accepted.
"""

from __future__ import annotations

import json
import random
import socket
import time

from .crypto import aes_decrypt

DISCOVERY_PORT = 6666
BROADCAST_ADDR = "255.255.255.255"
STATIC_DISCOVERY_KEY = b"T54uednca587".ljust(32, b"\x00")


def build_discovery_request(user_id: str, pairing: bool = False) -> dict:
    return {
        "protocolVer": "2.0.0",
        "service": "device",
        "method": "devDiscoveryReq",
        "seq": str(random.randint(0, 999999999)).zfill(9),
        "srcAddr": f"0.{user_id}",
        "tst": int(time.time() * 1000),
        "payload": {
            "extends": {},
            "localCtrFlag": 0 if pairing else 1,
            "timestamp": str(int(time.time() * 1000)),
        },
    }


def _decode(data: bytes) -> dict | None:
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError):
        pass
    try:
        return json.loads(aes_decrypt(data, STATIC_DISCOVERY_KEY))
    except Exception:
        return None


def parse_discovery_response(data: bytes) -> tuple[str, str] | None:
    """Return ``(device_id, ip_address)`` or None if this is not a discovery reply."""
    message = _decode(data)
    if not isinstance(message, dict):
        return None
    if message.get("method") != "devDiscoveryResp":
        return None
    payload = message.get("payload") or {}
    dev_id = payload.get("devId")
    if not dev_id:
        return None
    return dev_id, payload.get("ipAddress")


class Discoverer:
    """Broadcast discovery requests and collect replies for a few seconds."""

    def __init__(self, user_id: str, timeout: float = 5.0, interval: float = 1.0) -> None:
        self.user_id = user_id
        self.timeout = timeout
        self.interval = interval
        self.found: dict[str, str] = {}

    def run(self) -> dict[str, str]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", DISCOVERY_PORT))
        except OSError:
            sock.bind(("", 0))
        sock.settimeout(0.5)
        deadline = time.time() + self.timeout
        message = json.dumps(build_discovery_request(self.user_id)).encode()
        try:
            while time.time() < deadline:
                try:
                    sock.sendto(message, (BROADCAST_ADDR, DISCOVERY_PORT))
                except OSError:
                    pass
                try:
                    data, addr = sock.recvfrom(65535)
                except (socket.timeout, TimeoutError):
                    time.sleep(self.interval)
                    continue
                result = parse_discovery_response(data)
                if result:
                    dev_id, ip = result
                    self.found[dev_id] = ip or addr[0]
        finally:
            sock.close()
        return self.found
