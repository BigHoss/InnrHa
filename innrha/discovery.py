"""LAN discovery for innr/Arnoo WiFi bulbs (UDP port 6666).

The bulb answers a ``devDiscoveryReq`` with a ``devDiscoveryResp`` carrying
``devId``, ``ip``, ``conMode`` and ``lanMode``. Both directions are AES-ECB
encrypted with the platform's static key. Verified on a real bulb: encrypted
*unicast* gets a reply; broadcast does not. So discovery sweeps the local /24
with unicast requests.
"""

from __future__ import annotations

import json
import random
import socket
import time

from .crypto import aes_decrypt, aes_encrypt

DISCOVERY_PORT = 6666
BROADCAST_ADDR = "255.255.255.255"
STATIC_DISCOVERY_KEY = b"T54uednca587".ljust(32, b"\x00")


def build_discovery_request(user_id: str, pairing: bool = False) -> dict:
    now = int(time.time() * 1000)
    return {
        "protocolVer": "2.0.0",
        "service": "device",
        "method": "devDiscoveryReq",
        "seq": str(random.randint(0, 999999999)).zfill(9),
        "srcAddr": f"0.{user_id}",
        "tst": now,
        "payload": {
            "extends": {},
            "localCtrFlag": 0 if pairing else 1,
            "timestamp": str(now),
        },
    }


def encode_discovery_request(message: dict) -> bytes:
    """AES-encrypt a discovery request with the static platform key."""
    return aes_encrypt(json.dumps(message).encode(), STATIC_DISCOVERY_KEY)


def _decode(data: bytes) -> dict | None:
    try:
        return json.loads(aes_decrypt(data, STATIC_DISCOVERY_KEY))
    except Exception:
        pass
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None


def parse_discovery_response(data: bytes) -> tuple[str, str | None] | None:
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
    return dev_id, payload.get("ip") or payload.get("ipAddress")


def local_ipv4() -> str | None:
    """Return this machine's LAN address (no packet is sent)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # TEST-NET; connect() on UDP sends nothing
        return probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()


def subnet_hosts(local_ip: str) -> list[str]:
    """All other host addresses in the local /24."""
    base = local_ip.rsplit(".", 1)[0]
    return [f"{base}.{i}" for i in range(1, 255) if f"{base}.{i}" != local_ip]


class Discoverer:
    """Send encrypted discovery requests to hosts and collect replies."""

    def __init__(
        self,
        user_id: str,
        timeout: float = 5.0,
        interval: float = 1.0,
        hosts: list[str] | None = None,
        port: int = DISCOVERY_PORT,
    ) -> None:
        self.user_id = user_id
        self.timeout = timeout
        self.interval = interval
        self.hosts = hosts
        self.port = port
        self.found: dict[str, str] = {}

    def targets(self) -> list[str]:
        if self.hosts is not None:
            return list(self.hosts)
        local = local_ipv4()
        if not local:
            return [BROADCAST_ADDR]
        return [BROADCAST_ADDR] + subnet_hosts(local)

    def run(self) -> dict[str, str]:
        # Bind an ephemeral local port. The bulb replies to the source port of
        # the request, so no fixed port is needed. Binding the target port here
        # (with SO_REUSEADDR, which Windows treats as port sharing) would make
        # the sender receive its own requests.
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", 0))
        sock.settimeout(0.2)

        body = encode_discovery_request(build_discovery_request(self.user_id))
        targets = [(host, self.port) for host in self.targets()]
        deadline = time.monotonic() + self.timeout
        try:
            while time.monotonic() < deadline:
                for target in targets:
                    try:
                        sock.sendto(body, target)
                    except OSError:
                        pass
                round_end = min(time.monotonic() + self.interval, deadline)
                while time.monotonic() < round_end:
                    try:
                        data, addr = sock.recvfrom(65535)
                    except OSError:
                        # timeouts, and ICMP port-unreachable resets on Windows
                        continue
                    result = parse_discovery_response(data)
                    if result:
                        dev_id, ip = result
                        self.found[dev_id] = ip or addr[0]
        finally:
            sock.close()
        return self.found


def resolve_ip(
    user_id: str,
    device_id: str,
    overrides: dict[str, str] | None = None,
    timeout: float = 5.0,
) -> str | None:
    """Configured IP wins; otherwise discover it on the LAN."""
    if overrides and overrides.get(device_id):
        return overrides[device_id]
    return Discoverer(user_id, timeout=timeout).run().get(device_id)
