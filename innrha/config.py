"""Configuration loading for innrha.

Config file (YAML) or environment variables. Env wins.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "innrha" / "config.yaml"


@dataclass
class Config:
    innr_username: str = ""
    innr_password: str = ""
    region: str = "eu"
    terminal_id: str | None = None
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_topic_prefix: str = "innr"
    ha_discovery_prefix: str = "homeassistant"
    poll_interval: float = 5.0
    device_ips: dict[str, str] = field(default_factory=dict)

    @property
    def base_url(self) -> str:
        return f"https://prod-{self.region}-api.arnoo.com/v17"


def load_config(path: str | Path | None = None) -> Config:
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    data: dict = {}
    if config_path.exists():
        data = yaml.safe_load(config_path.read_text()) or {}

    env = os.environ

    def pick(key: str, env_key: str, default=None):
        if env_key in env:
            return env[env_key]
        return data.get(key, default)

    config = Config(
        innr_username=pick("innr_username", "INNRHA_USERNAME", "") or "",
        innr_password=pick("innr_password", "INNRHA_PASSWORD", "") or "",
        region=(pick("region", "INNRHA_REGION", "eu") or "eu").lower(),
        terminal_id=pick("terminal_id", "INNRHA_TERMINAL_ID"),
        mqtt_host=pick("mqtt_host", "INNRHA_MQTT_HOST", "localhost") or "localhost",
        mqtt_port=int(pick("mqtt_port", "INNRHA_MQTT_PORT", 1883) or 1883),
        mqtt_username=pick("mqtt_username", "INNRHA_MQTT_USERNAME"),
        mqtt_password=pick("mqtt_password", "INNRHA_MQTT_PASSWORD"),
        mqtt_topic_prefix=pick("mqtt_topic_prefix", "INNRHA_MQTT_PREFIX", "innr") or "innr",
        ha_discovery_prefix=pick(
            "ha_discovery_prefix", "INNRHA_HA_PREFIX", "homeassistant"
        )
        or "homeassistant",
        poll_interval=float(pick("poll_interval", "INNRHA_POLL_INTERVAL", 5.0) or 5.0),
        device_ips=data.get("device_ips", {}) or {},
    )
    return config
