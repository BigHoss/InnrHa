"""MQTT bridge: bulb state -> MQTT, MQTT commands -> bulb, HA discovery payloads."""

from __future__ import annotations

import json
import re


def build_state_payload(attrs: dict) -> dict:
    payload: dict = {"state": "on" if attrs.get("OnOff") else "off"}
    if attrs.get("Dimming") is not None:
        payload["brightness"] = int(attrs["Dimming"])
    if attrs.get("CCT") is not None:
        payload["color_temp"] = int(attrs["CCT"])
    return payload


def build_discovery_payload(
    device_id: str,
    name: str,
    state_topic: str,
    command_topic: str,
    availability_topic: str,
    unique_id: str | None = None,
    supports_brightness: bool = True,
    supports_color_temp: bool = False,
) -> dict:
    payload = {
        "name": name,
        "unique_id": unique_id or f"innr_{device_id}",
        "state_topic": state_topic,
        "command_topic": command_topic,
        "availability_topic": availability_topic,
        "payload_on": "ON",
        "payload_off": "OFF",
    }
    if supports_brightness:
        payload["brightness"] = True
        payload["brightness_scale"] = 100
    if supports_color_temp:
        payload["color_temp"] = True
    return payload


def parse_command(payload: str) -> dict | None:
    """Parse an MQTT command into a bulb attribute dict."""
    if payload is None:
        return None
    text = payload.strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        return {k: v for k, v in data.items() if k in ("OnOff", "Dimming", "RGBW", "CCT")}
    lowered = text.lower()
    if lowered == "on":
        return {"OnOff": 1}
    if lowered == "off":
        return {"OnOff": 0}
    if lowered == "toggle":
        return {"OnOff": 1}
    match = re.fullmatch(r"brightness\s+(-?\d+)", lowered)
    if match:
        return {"Dimming": max(0, min(100, int(match.group(1))))}
    return None
