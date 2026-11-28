"""The long-running MQTT bridge.

Keeps one TCP session per bulb, publishes state to MQTT, subscribes to the
per-device command topic and pushes HA MQTT discovery configs.

Bulb IPs come from ``device_ips`` in the config when set, otherwise from LAN
discovery. The cloud's ``ipAddress`` is not used: it reports the router.
"""

from __future__ import annotations

import json
import time

from .bridge import build_discovery_payload, build_state_payload, parse_command
from .cloud import InnrCloud
from .config import Config
from .crypto import device_key
from .device import DeviceClient
from .discovery import Discoverer
from .session import ensure_session, session_client

REDISCOVER_INTERVAL = 60.0


class BulbSession:
    """One bulb: a TCP client plus its MQTT topics."""

    def __init__(self, config: Config, cloud: InnrCloud, device, ip: str | None) -> None:
        self.config = config
        self.cloud = cloud
        self.device = device
        prefix = config.mqtt_topic_prefix
        self.state_topic = f"{prefix}/{device.device_id}/state"
        self.command_topic = f"{prefix}/{device.device_id}/set"
        self.availability_topic = f"{prefix}/{device.device_id}/availability"
        self.discovery_topic = (
            f"{config.ha_discovery_prefix}/light/innr_{device.device_id}/config"
        )
        self.client = DeviceClient(
            ip_address=ip or "",
            device_id=device.device_id,
            user_id=cloud.user_id,
            password=device.password,
            aes_key=device_key(device.aes_key),
        )

    @property
    def ip(self) -> str:
        return self.client.ip_address

    def set_ip(self, ip: str) -> None:
        self.client.ip_address = ip

    @property
    def online(self) -> bool:
        return self.client.online

    def connect(self) -> bool:
        if not self.client.connect():
            return False
        try:
            # The bulb sends nothing after login; ask for the full state.
            self.client.get_attr()
        except OSError:
            return False
        return True

    def publish_state(self, mqtt_client) -> None:
        payload = build_state_payload(self.client.state)
        mqtt_client.publish(self.state_topic, json.dumps(payload), qos=1, retain=True)

    def publish_discovery(self, mqtt_client) -> None:
        payload = build_discovery_payload(
            device_id=self.device.device_id,
            name=self.device.name,
            state_topic=self.state_topic,
            command_topic=self.command_topic,
            availability_topic=self.availability_topic,
            supports_brightness=True,
            supports_color_temp=False,
        )
        mqtt_client.publish(self.discovery_topic, json.dumps(payload), qos=1, retain=True)


def _discover(cloud: InnrCloud) -> dict[str, str]:
    return Discoverer(cloud.user_id, timeout=5.0).run()


def run_daemon(config: Config, mqtt_module) -> int:
    cloud = session_client(config)
    ensure_session(cloud)
    devices = cloud.get_all_devices()
    if not devices:
        print("no devices found in the innr account", flush=True)
        return 1

    found = _discover(cloud)
    last_discovery = time.monotonic()

    client = mqtt_module.Client(mqtt_module.CallbackAPIVersion.VERSION2)
    if config.mqtt_username:
        client.username_pw_set(config.mqtt_username, config.mqtt_password)
    client.connect(config.mqtt_host, config.mqtt_port, 60)
    client.loop_start()

    sessions: dict[str, BulbSession] = {}
    for device in devices:
        ip = config.device_ips.get(device.device_id) or found.get(device.device_id)
        session = BulbSession(config, cloud, device, ip)
        sessions[device.device_id] = session
        session.publish_discovery(client)
        client.subscribe(session.command_topic, qos=1)
        if not ip:
            print(f"{device.name}: no IP yet, will retry discovery", flush=True)
        if session.connect():
            client.publish(session.availability_topic, "online", qos=1, retain=True)
            session.publish_state(client)

    def on_message(mqtt_client, userdata, message):
        session = sessions.get(message.topic.rsplit("/", 1)[0].rsplit("/", 1)[-1])
        if session is None:
            return
        attr = parse_command(message.payload.decode(errors="replace"))
        if not attr:
            return
        try:
            session.client.set_attr(attr)
        except (OSError, ConnectionError) as exc:
            print(f"{session.device.name}: command failed: {exc}", flush=True)

    client.on_message = on_message

    try:
        while True:
            offline = [s for s in sessions.values() if not s.online]
            if offline and time.monotonic() - last_discovery >= REDISCOVER_INTERVAL:
                found = _discover(cloud)
                last_discovery = time.monotonic()
                for session in offline:
                    device_id = session.device.device_id
                    ip = config.device_ips.get(device_id) or found.get(device_id)
                    if ip and ip != session.ip:
                        session.set_ip(ip)

            for session in sessions.values():
                if not session.online and not session.connect():
                    client.publish(session.availability_topic, "offline", qos=1, retain=True)
                    continue
                session.client.poll(timeout=1.0)
                if session.client.state:
                    session.publish_state(client)
            time.sleep(config.poll_interval)
    except KeyboardInterrupt:
        pass
    finally:
        for session in sessions.values():
            session.client.close()
        client.loop_stop()
        client.disconnect()
    return 0
