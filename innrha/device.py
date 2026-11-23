"""Local TCP client for the innr/Arnoo bulb protocol (TCP port 10000).

Flow: connect -> send login (msg_type 1) -> receive ack -> then send
``setDevAttrReq`` / ``getDevAttrReq`` envelopes and read attribute
notifications. Bodies are AES-ECB encrypted with the device key.
"""

from __future__ import annotations

import json
import socket
import struct
import time

from .crypto import decrypt_json, device_key, encrypt_json
from .frame import HEADER, HEADER_SIZE, MAGIC, MSG_ACTION, MSG_LOGIN, MSG_PING, encode_frame

DEVICE_PORT = 10000


def build_login_message(user_id: str, device_id: str, password: str, seq: str) -> dict:
    return {
        "seq": seq,
        "srcAddr": user_id,
        "deviceId": device_id,
        "payload": {"userId": user_id, "password": password},
    }


def build_set_attr_message(
    user_id: str,
    device_id: str,
    password: str,
    asc_number: int,
    attr: dict,
    seq: str,
    simple_version: str | None = None,
) -> dict:
    msg = {
        "method": "setDevAttrReq",
        "service": "device",
        "seq": seq,
        "userId": user_id,
        "deviceId": device_id,
        "password": password,
        "ascNumber": asc_number,
        "attr": attr,
    }
    if simple_version:
        msg["simpleVersion"] = simple_version
    return msg


def build_get_attr_message(
    user_id: str, device_id: str, password: str, asc_number: int, seq: str
) -> dict:
    return {
        "method": "getDevAttrReq",
        "service": "device",
        "seq": seq,
        "userId": user_id,
        "deviceId": device_id,
        "password": password,
        "ascNumber": asc_number,
    }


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
        self.asc_number = 0
        self.state: dict = {}
        self.on_update = None

        self._seq = 1
        self._login_uuid = 0
        self._buf = b""

    def _next_seq(self) -> str:
        self._seq += 1
        return "ha93" + str(self._seq).zfill(5)

    def connect(self) -> bool:
        self.close()
        try:
            sock = socket.create_connection((self.ip_address, self.port), timeout=self.timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = sock
            self._buf = b""
            return self.login()
        except OSError:
            self.sock = None
            self.online = False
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
        body = encrypt_json(msg, self.aes_key)
        self.sock.sendall(encode_frame(body, msg_type))

    def _recv_frame(self) -> tuple[int, bytes]:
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

    def login(self) -> bool:
        self._login_uuid += 1
        seq = str(int(time.time() * 1000) + self._login_uuid)[-9:]
        try:
            self._send(
                build_login_message(self.user_id, self.device_id, self.password or "", seq),
                MSG_LOGIN,
            )
            _, body = self._recv_frame()
            response = decrypt_json(body, self.aes_key)
        except (OSError, ConnectionError, ValueError):
            self.online = False
            return False

        ack = response.get("ack") or {}
        if ack.get("code") != 200:
            self.online = False
            return False
        payload = response.get("payload") or {}
        self.asc_number = int(payload.get("ascNumber", 0)) + 1
        self.online = True
        return True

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

    def get_attr(self) -> None:
        self._send(
            build_get_attr_message(
                self.user_id,
                self.device_id,
                self.password or "",
                self.asc_number,
                self._next_seq(),
            )
        )

    def ping(self) -> None:
        self._send({"method": "ping", "service": "device", "seq": self._next_seq()}, MSG_PING)

    def poll(self, timeout: float = 1.0) -> dict:
        """Read pending frames until the socket goes quiet; returns latest attrs."""
        if not self.sock:
            return self.state
        self.sock.settimeout(timeout)
        try:
            while True:
                _, body = self._recv_frame()
                message = decrypt_json(body, self.aes_key)
                payload = message.get("payload") or {}
                if payload.get("ascNumber"):
                    self.asc_number = int(payload["ascNumber"])
                attrs = payload.get("attr")
                if attrs:
                    self.state.update(attrs)
                    if self.on_update:
                        self.on_update(self.state)
        except (socket.timeout, TimeoutError):
            pass
        except (OSError, ConnectionError, ValueError):
            self.online = False
        return self.state

    # convenience wrappers -------------------------------------------------
    def turn_on(self, brightness: int | None = None) -> None:
        attr = {"OnOff": 1}
        if brightness is not None:
            attr["Dimming"] = max(0, min(100, int(brightness)))
        self.set_attr(attr)

    def turn_off(self) -> None:
        self.set_attr({"OnOff": 0})
