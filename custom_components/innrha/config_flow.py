"""Setup flow: one innr cloud login to collect device secrets, then local only."""

from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant

from .cloud import InnrCloud
from .const import CONF_DEVICES, CONF_REGION, CONF_USER_ID, DOMAIN
from .discovery import Discoverer

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required("username"): str,
        vol.Required("password"): str,
        vol.Required(CONF_REGION, default="eu"): vol.In(["eu", "us"]),
    }
)


def _bootstrap(username: str, password: str, region: str) -> dict[str, Any]:
    """Log in to innr once and collect every bulb's local secrets.

    Blocking; runs in an executor. After this the integration never needs
    the cloud again.
    """
    cloud = InnrCloud(username, password, region=region)
    cloud.login()
    devices = []
    for house in cloud.get_houses():
        for raw in cloud.get_devices(house["id"]):
            if raw.get("type") != "light":
                continue
            devices.append(
                {
                    "device_id": raw["id"],
                    "name": raw.get("name") or raw["id"],
                    "password": raw.get("password"),
                    "aes_key": (raw.get("aesKey") or [None])[0],
                    "mac": raw.get("mac"),
                }
            )
    return {CONF_USER_ID: cloud.user_id, CONF_DEVICES: devices}


def _discover(user_id: str) -> dict[str, str]:
    return Discoverer(user_id, timeout=5.0).run()


class InnrConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow: innr login, then device list."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input["username"].lower())
            self._abort_if_unique_id_configured()
            try:
                data = await self.hass.async_add_executor_job(
                    _bootstrap,
                    user_input["username"],
                    user_input["password"],
                    user_input[CONF_REGION],
                )
            except Exception:  # noqa: BLE001 - surface any login failure
                errors["base"] = "cannot_connect"
            else:
                if not data[CONF_DEVICES]:
                    errors["base"] = "no_devices"
                else:
                    found = await self.hass.async_add_executor_job(
                        _discover, data[CONF_USER_ID]
                    )
                    for device in data[CONF_DEVICES]:
                        device["ip"] = found.get(device["device_id"])
                    return self.async_create_entry(
                        title=user_input["username"],
                        data={CONF_REGION: user_input[CONF_REGION], **data},
                    )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )
