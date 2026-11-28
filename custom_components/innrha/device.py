"""Local TCP client for the innr/Arnoo bulb protocol (TCP port 10000).

Verified against a real innr WRF-764 bulb:

  frame  = magic 0x1EED (2B) | msgType (2B) | bodyLen (4B) | body
  body   = AES-ECB/PKCS7 of a JSON envelope, key = first 16 bytes of aesKey

Envelope rules:
  - login: service/method at top level; userId/password/timestamp in payload
  - actions: userId/password/ascNumber/attr inside payload; deviceId and
    password at top level
  - payload.ascNumber must be present; the bulb does not check its value
  - seq is always 9 characters; longer seqs corrupt the reply
  - the bulb closes sockets idle for ~30 s, so a getDevAttrReq is sent
    periodically while connected
"""

from __future__ import annotations

import json
import socket
import time

from .crypto import decrypt_json, encrypt_json
from .frame import HEADER, HEADER_SIZE, MAGIC, MSG_ACTION, MSG_LOGIN, encode_frame

DEVICE_PORT = 10000
KEEPALIVE_INTERVAL = 10.0
STATE_ATTRS = ["OnOff", "Dimming", "RGBW", "CCT"]


def build_login_message(user_id: str, device_id: str, password: str, seq: str) -> dict:
    return {
        "service": "device",
        "method": "loginReq",
        "seq": seq,
        "srcAddr": user_id,
        "deviceId": device_id,
        "payload": {
            "userId": user_id,
            "password": password,
            "timestamp": str(int(time.time() * 1000)),
        },
    }


def _action(
    method: str,
    user_id: str,
    device_id: str,
    password: str,
    asc_number: int,
    seq: str,
    attr=None,
    simple_version: str | None = None,
) -> dict:
    payload: dict = {"userId": user_id, "password": password, "ascNumber": asc_number}
    if attr is not None:
        payload["attr"] = attr
    msg: dict = {
        "service": "device",
        "method": method,
        "seq": seq,
        "srcAddr": user_id,
        "deviceId": device_id,
        "password": password,
        "payload": payload,
    }
    if simple_version:
        msg["simpleVersion"] = simple_version
    return msg


def build_set_attr_message(
    user_id: str,
    device_id: str,
    password: str,
    asc_number: int,
    attr: dict,
    seq: str,
    simple_version: str | None = None,
) -> dict:
    return _action(
        "setDevAttrReq", user_id, device_id, password, asc_number, seq,
        attr=attr, simple_version=simple_version,
    )


def build_get_attr_message(
    user_id: str,
    device_id: str,
    password: str,
    asc_number: int,
    seq: str,
    attr: list[str] | None = None,
) -> dict:
    return _action(
        "getDevAttrReq", user_id, device_id, password, asc_number, seq,
        attr=list(attr) if attr is not None else list(STATE_ATTRS),
    )


def tuple_to_rgbw(rgbw: tuple[int, int, int, int]) -> int:
    r, g, b, w = rgbw
    return (r << 24) | (g << 16) | (b << 8) | w


def rgbw_to_tuple(value: int) -> tuple[int, int, int, int]:
    value &= 0xFFFFFFFF
    return (
        (value >> 24) & 0xFF,
        (value >> 16) & 0xFF,
        (value >> 8) & 0xFF,
        value & 0xFF,
    )


class DeviceClient:
    """One TCP session with one bulb."""

    def __init__(
        self,
        ip_address: str,
        device_id: str,
        user_id: str,
        password: str | None,
        aes_key: bytes | None,
        port: int = DEVICE_PORT,
        simple_version: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.ip_address = ip_address
        self.port = port
        self.device_id = device_id
        self.user_id = user_id
        self.password = password
        self.aes_key = aes_key
        self.simple_version = simple_version
        self.timeout = timeout

        self.sock: socket.socket | None = None
        self.online = False
        self.last_error: str | None = None
        self.asc_number = 0
        self.state: dict = {}
        self.on_update = None

        self._seq = 0
        self._login_uuid = 0
        self._buf = b""
        self._last_tx = 0.0

    # transport ------------------------------------------------------------
    def _next_seq(self) -> str:
        # Always 9 characters: the bulb corrupts replies to longer seq values.
        self._seq = self._seq % 99999 + 1
        return "ha93" + str(self._seq).zfill(5)

    def connect(self, attempts: int = 3, backoff: float = 1.0) -> bool:
        """Open and log in. The bulb sometimes drops a login during quick
        reconnects, so a failed attempt is retried after a short pause."""
        for attempt in range(attempts):
            if self._connect_once():
                return True
            if attempt < attempts - 1:
                time.sleep(backoff)
        return False

    def _connect_once(self) -> bool:
        self.close()
        if not self.ip_address:
            self.last_error = "no IP address"
            return False
        try:
            sock = socket.create_connection((self.ip_address, self.port), timeout=self.timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = sock
            self._buf = b""
            return self.login()
        except OSError as exc:
            self.last_error = f"connect {self.ip_address}:{self.port} failed: {exc}"
            self.close()
            return False

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.online = False

    def _send(self, msg: dict, msg_type: int = MSG_ACTION) -> None:
        if not self.sock:
            raise ConnectionError("device offline")
        self.sock.sendall(encode_frame(encrypt_json(msg, self.aes_key), msg_type))
        self._last_tx = time.monotonic()

    def _recv_frame(self) -> tuple[int, bytes]:
        if not self.sock:
            raise ConnectionError("device offline")
        while len(self._buf) < HEADER_SIZE:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("socket closed")
            self._buf += chunk
        magic, msg_type, body_len = HEADER.unpack(self._buf[:HEADER_SIZE])
        if magic != MAGIC:
            raise ConnectionError(f"bad magic 0x{magic:04x}")
        while len(self._buf) < HEADER_SIZE + body_len:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("socket closed")
            self._buf += chunk
        body = self._buf[HEADER_SIZE : HEADER_SIZE + body_len]
        self._buf = self._buf[HEADER_SIZE + body_len :]
        return msg_type, body

    def _await(self, method: str, attempts: int = 5) -> dict | None:
        """Read frames until one with ``method`` arrives (other frames are skipped)."""
        for _ in range(attempts):
            _, body = self._recv_frame()
            message = decrypt_json(body, self.aes_key)
            if message.get("method") == method:
                return message
        return None

    # session --------------------------------------------------------------
    def login(self) -> bool:
        self._login_uuid += 1
        seq = str(int(time.time() * 1000) + self._login_uuid)[-9:]
        try:
            self._send(
                build_login_message(self.user_id, self.device_id, self.password or "", seq),
                MSG_LOGIN,
            )
            response = self._await("loginResp")
        except (OSError, ConnectionError, ValueError) as exc:
            self.last_error = f"login I/O failed: {type(exc).__name__}: {exc}"
            self.online = False
            return False

        if response is None:
            self.last_error = "no loginResp received"
            self.online = False
            return False
        ack = response.get("ack") or {}
        if ack.get("code") != 200:
            self.last_error = f"login refused: {ack}"
            self.online = False
            return False
        self.last_error = None
        payload = response.get("payload") or {}
        self.asc_number = int(payload.get("ascNumber", 0))
        self.online = True
        return True

    # commands -------------------------------------------------------------
    def set_attr(self, attr: dict) -> None:
        self._send(
            build_set_attr_message(
                self.user_id,
                self.device_id,
                self.password or "",
                self.asc_number,
                attr,
                self._next_seq(),
                self.simple_version,
            )
        )

    def get_attr(self, attr: list[str] | None = None) -> None:
        self._send(
            build_get_attr_message(
                self.user_id,
                self.device_id,
                self.password or "",
                self.asc_number,
                self._next_seq(),
                attr,
            )
        )

    def _keepalive_if_due(self) -> None:
        if self.sock and time.monotonic() - self._last_tx >= KEEPALIVE_INTERVAL:
            self.get_attr()

    def poll(self, timeout: float = 1.0) -> dict:
        """Read pending frames until the socket goes quiet; returns latest attrs."""
        if not self.sock:
            return self.state
        try:
            self._keepalive_if_due()
            self.sock.settimeout(timeout)
            while True:
                _, body = self._recv_frame()
                self._apply(decrypt_json(body, self.aes_key))
        except (socket.timeout, TimeoutError):
            pass
        except (OSError, ConnectionError, ValueError):
            self.online = False
        return self.state

    def _apply(self, message: dict) -> None:
        payload = message.get("payload") or {}
        if payload.get("ascNumber"):
            self.asc_number = int(payload["ascNumber"])
        attrs = payload.get("attr")
        if attrs:
            self.state.update(attrs)
            if self.on_update:
                self.on_update(self.state)

    # convenience wrappers -------------------------------------------------
    def turn_on(self, brightness: int | None = None) -> None:
        attr = {"OnOff": 1}
        if brightness is not None:
            attr["Dimming"] = max(0, min(100, int(brightness)))
        self.set_attr(attr)

    def turn_off(self) -> None:
        self.set_attr({"OnOff": 0})
