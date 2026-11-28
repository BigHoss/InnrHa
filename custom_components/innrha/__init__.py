"""innr WiFi bulbs: local LAN control, no cloud needed after setup."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_DEVICES, CONF_USER_ID, DOMAIN
from .coordinator import BulbCoordinator

PLATFORMS = ["light"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    user_id = entry.data[CONF_USER_ID]

    def remember_ip(device_id: str, ip: str) -> None:
        """Persist a rediscovered bulb IP so restarts start from it."""
        devices = []
        for device in entry.data[CONF_DEVICES]:
            if device["device_id"] == device_id:
                device = {**device, "ip": ip}
            devices.append(device)
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_DEVICES: devices}
        )

    coordinators: dict[str, BulbCoordinator] = {}
    for device in entry.data[CONF_DEVICES]:
        coordinator = BulbCoordinator(
            hass, device=device, user_id=user_id, on_rediscover=remember_ip
        )
        await coordinator.async_config_entry_first_refresh()
        coordinators[device["device_id"]] = coordinator

    entry.runtime_data = coordinators
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for coordinator in entry.runtime_data.values():
            await hass.async_add_executor_job(coordinator.client.close)
    return unloaded
