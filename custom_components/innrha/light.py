"""Light entities for innr WiFi bulbs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BulbCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(
        InnrLight(coordinator) for coordinator in entry.runtime_data.values()
    )


class InnrLight(CoordinatorEntity[BulbCoordinator], LightEntity):
    """A dimmable innr bulb."""

    _attr_has_entity_name = True
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coordinator: BulbCoordinator) -> None:
        super().__init__(coordinator)
        device = coordinator.device
        self._attr_unique_id = device["device_id"]
        self._attr_name = None  # use the device name
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["device_id"])},
            "name": device["name"],
            "manufacturer": "innr",
            "model": "WRF 764-2 WiFi Filament",
            "connections": {("mac", device["mac"])} if device.get("mac") else set(),
        }

    @property
    def _state(self) -> dict[str, Any]:
        return self.coordinator.data or {}

    @property
    def available(self) -> bool:
        return super().available and bool(self.coordinator.data)

    @property
    def is_on(self) -> bool:
        return bool(self._state.get("OnOff"))

    @property
    def brightness(self) -> int | None:
        dimming = self._state.get("Dimming")
        if dimming is None:
            return None
        return round(int(dimming) * 255 / 100)

    async def async_turn_on(self, **kwargs: Any) -> None:
        attr: dict[str, Any] = {"OnOff": 1}
        if ATTR_BRIGHTNESS in kwargs:
            attr["Dimming"] = round(kwargs[ATTR_BRIGHTNESS] * 100 / 255)
        await self.coordinator.async_send(attr)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_send({"OnOff": 0})
