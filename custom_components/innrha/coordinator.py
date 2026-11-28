"""One coordinator per bulb: a persistent LAN session polled by Home Assistant."""

from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, POLL_INTERVAL_SECONDS, REDISCOVER_INTERVAL_SECONDS
from .crypto import device_key
from .device import DeviceClient
from .discovery import Discoverer

_LOGGER = logging.getLogger(__name__)


class BulbCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Owns the TCP session to one bulb.

    All socket work goes through ``self._lock`` and runs in an executor thread,
    so the event loop never blocks.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        device: dict[str, Any],
        user_id: str,
        on_rediscover,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"innrha {device['name']}",
            update_interval=timedelta(seconds=POLL_INTERVAL_SECONDS),
        )
        self.device = device
        self.user_id = user_id
        self._on_rediscover = on_rediscover
        self._lock = threading.Lock()
        self._last_discovery = 0.0
        self.client = DeviceClient(
            ip_address=device.get("ip") or "",
            device_id=device["device_id"],
            user_id=user_id,
            password=device.get("password"),
            aes_key=device_key(device.get("aes_key")),
        )

    @property
    def device_id(self) -> str:
        return self.device["device_id"]

    # blocking helpers (run in executor) -----------------------------------
    def _refresh_blocking(self) -> dict[str, Any]:
        with self._lock:
            if not self.client.online:
                if not self.client.connect():
                    self._maybe_rediscover()
                    raise ConnectionError(self.client.last_error or "offline")
                self.client.get_attr()
            self.client.poll(timeout=1.0)
            if not self.client.online:
                raise ConnectionError(self.client.last_error or "connection lost")
            return dict(self.client.state)

    def _maybe_rediscover(self) -> None:
        if time.monotonic() - self._last_discovery < REDISCOVER_INTERVAL_SECONDS:
            return
        self._last_discovery = time.monotonic()
        found = Discoverer(self.user_id, timeout=5.0).run()
        ip = found.get(self.device_id)
        if ip and ip != self.client.ip_address:
            self.client.ip_address = ip
            self._on_rediscover(self.device_id, ip)

    def _send_blocking(self, attr: dict[str, Any]) -> None:
        with self._lock:
            if not self.client.online and not self.client.connect():
                raise ConnectionError(self.client.last_error or "offline")
            self.client.set_attr(attr)

    # coordinator API -------------------------------------------------------
    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.hass.async_add_executor_job(self._refresh_blocking)
        except (OSError, ConnectionError, ValueError) as exc:
            raise UpdateFailed(str(exc)) from exc

    async def async_send(self, attr: dict[str, Any]) -> None:
        await self.hass.async_add_executor_job(self._send_blocking, attr)
        await self.async_request_refresh()
