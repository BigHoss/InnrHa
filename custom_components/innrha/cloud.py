"""Innr cloud (Arnoo tenant) REST client — bootstrap only.

innr is a white-label tenant on the Arnoo/AiDot platform. Authentication is a
password-MD5 login against ``/v17/users/loginWithEmailPassword``; the device
list from ``/v17/devices`` carries the per-device secrets (``aesKey``,
``password``) that the local TCP protocol needs. After that bootstrap the
cloud is not used for control at all.
"""

from __future__ import annotations

import hashlib
import random
import string
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

APP_ID = "1260140618008576002"
PACK_NAME = "com.innr.lcng"
API_VERSION = "v17"
DEFAULT_REGION = "eu"
WEB_VERSION = "2.6.3"
NATIVE_VERSION = "2.6.2"
BUILD_NUMBER = 2012251589
# The innr app identifies as a Galaxy A51; other UAs get rejected.
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13; SM-A515F) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/133.0.6943.137 Mobile Safari/537.36 Leedarson"
)
COUNTRY_KEYS = {"eu": "region:Netherlands", "us": "region:United States"}


def base_url(region: str = DEFAULT_REGION) -> str:
    return f"https://prod-{region.lower()}-api.arnoo.com/{API_VERSION}"


def generate_terminal_id(size: int = 21) -> str:
    alphabet = string.ascii_letters + string.digits + "_-"
    return "".join(random.choice(alphabet) for _ in range(size))


def md5_hex(value: str) -> str:
    return hashlib.md5(value.encode()).hexdigest()


def _trace_id() -> str:
    now = datetime.now(timezone.utc)
    return f"{now.strftime('%Y-%m-%d %H:%M:%S')}.{now.microsecond // 1000:03d}.{random.randint(0, 999999):06d}"


def build_headers(token: str | None = None, user_id: str | None = None) -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Origin": "https://127.0.0.1:10501",
        "Referer": "https://127.0.0.1:10501/",
        "appId": APP_ID,
        "locale": "en-US",
        "terminal": "app",
        "start": str(int(time.time() * 1000)),
        "traceId": _trace_id(),
        "webVersion": WEB_VERSION,
        "X-Requested-With": PACK_NAME,
    }
    if token:
        headers["token"] = token
    if user_id:
        headers["owner"] = user_id
    return headers


def build_login_body(
    username: str,
    password: str,
    terminal_id: str,
    country_key: str = "region:Netherlands",
) -> dict:
    return {
        "username": username,
        "password": md5_hex(password),
        "countryKey": country_key,
        "nativeVersion": NATIVE_VERSION,
        "buildNumber": BUILD_NUMBER,
        "osVersion": "16",
        "os": 2,
        "packName": PACK_NAME,
        "terminalModelName": "samsung/SM-A515F",
        "terminalName": "Galaxy A51",
        "terminalId": terminal_id,
        "area": "GMT",
        "webVersion": WEB_VERSION,
        "webViewVersion": "133.0.6943.137",
    }


@dataclass
class Device:
    device_id: str
    name: str
    mac: str | None = None
    model_id: str | None = None
    password: str | None = None
    aes_key: str | None = None
    parent_id: str | None = None
    ip_address: str | None = None
    raw: dict | None = None


def parse_device(raw: dict) -> Device:
    properties = raw.get("properties") or {}
    aes = raw.get("aesKey") or []
    aes_key = aes[0] if isinstance(aes, (list, tuple)) and aes else aes if isinstance(aes, str) else None
    return Device(
        device_id=raw.get("id", ""),
        name=raw.get("name") or raw.get("id", ""),
        mac=raw.get("mac"),
        model_id=raw.get("modelId"),
        password=raw.get("password"),
        aes_key=aes_key,
        parent_id=raw.get("parentId"),
        ip_address=properties.get("ipAddress"),
        raw=raw,
    )


class InnrCloud:
    """Thin client over the innr tenant API."""

    def __init__(
        self,
        username: str,
        password: str,
        region: str = DEFAULT_REGION,
        terminal_id: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.username = username
        self.password = password
        self.region = region.lower()
        self.terminal_id = terminal_id or generate_terminal_id()
        self._client = client or httpx.Client(timeout=20.0)
        self.access_token: str | None = None
        self.refresh_token: str | None = None
        self.user_id: str | None = None

    @property
    def base(self) -> str:
        return base_url(self.region)

    def login(self) -> dict:
        body = build_login_body(
            self.username,
            self.password,
            self.terminal_id,
            country_key=COUNTRY_KEYS.get(self.region, "region:Netherlands"),
        )
        response = self._client.post(
            f"{self.base}/users/loginWithEmailPassword",
            json=body,
            headers=build_headers(),
        )
        data = response.json()
        if not data.get("accessToken"):
            raise RuntimeError(f"login failed: {data}")
        self.access_token = data["accessToken"]
        self.refresh_token = data.get("refreshToken")
        self.user_id = data.get("id")
        return data

    def _auth_headers(self, extra: dict | None = None) -> dict[str, str]:
        headers = build_headers(self.access_token, self.user_id)
        if extra:
            headers.update(extra)
        return headers

    def get(self, path: str, extra_headers: dict | None = None) -> object:
        response = self._client.get(
            f"{self.base}{path}", headers=self._auth_headers(extra_headers)
        )
        if response.status_code in (401, 403):
            self.refresh_access_token()
            response = self._client.get(
                f"{self.base}{path}", headers=self._auth_headers(extra_headers)
            )
        response.raise_for_status()
        return response.json()

    def refresh_access_token(self) -> None:
        if not self.refresh_token:
            raise RuntimeError("no refresh token")
        response = self._client.post(
            f"{self.base}/users/refreshToken",
            json={"refreshToken": self.refresh_token},
            headers=build_headers(),
        )
        data = response.json()
        if not data.get("accessToken"):
            raise RuntimeError(f"token refresh failed: {data}")
        self.access_token = data["accessToken"]
        if data.get("refreshToken"):
            self.refresh_token = data["refreshToken"]

    def get_houses(self) -> list[dict]:
        return self.get("/houses?isDefault=true") or []

    def get_devices(self, house_id: str) -> list[dict]:
        return self.get(f"/devices?houseId={house_id}") or []

    def get_all_devices(self) -> list[Device]:
        devices: list[Device] = []
        for house in self.get_houses():
            for raw in self.get_devices(house["id"]):
                devices.append(parse_device(raw))
        return devices

    def get_mqtt_config(self, house_id: str) -> dict:
        return self.get("/commons/mqttConfig?allowApp=", {"houseId": house_id})
