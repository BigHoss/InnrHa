"""CLI entry point.

Commands:
    dump-devices   login to the innr cloud and print the device list + secrets
    discover       find bulbs on the LAN (encrypted unicast sweep), print devId -> IP
    control        control one bulb locally (on / off / brightness N / JSON)
    daemon         run the MQTT bridge for Home Assistant
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from .bridge import parse_command
from .cloud import InnrCloud
from .config import Config, load_config
from .crypto import device_key
from .device import DeviceClient
from .discovery import Discoverer, resolve_ip
from .session import ensure_session, session_client


def _cloud(config: Config) -> InnrCloud:
    """Cloud client that reuses the persisted session.

    A fresh login makes innr mail the account owner 'a new device logged in',
    so the session (terminalId + tokens) is persisted and reused.
    """
    cloud = session_client(config)
    ensure_session(cloud)
    return cloud


def cmd_dump_devices(config: Config, args) -> int:
    cloud = _cloud(config)
    print(f"userId: {cloud.user_id}")
    for device in cloud.get_all_devices():
        print(
            json.dumps(
                {
                    "id": device.device_id,
                    "name": device.name,
                    "model": device.model_id,
                    "mac": device.mac,
                    "aes_key": device.aes_key,
                    "password": device.password,
                    "parent_id": device.parent_id,
                },
                indent=2,
            )
        )
    return 0


def cmd_discover(config: Config, args) -> int:
    cloud = _cloud(config)
    found = Discoverer(cloud.user_id, timeout=args.timeout).run()
    for dev_id, ip in found.items():
        print(f"{dev_id}\t{ip}")
    if not found:
        print("no devices answered", file=sys.stderr)
        return 1
    return 0


def cmd_control(config: Config, args) -> int:
    cloud = _cloud(config)
    devices = {d.device_id: d for d in cloud.get_all_devices()}
    device = devices.get(args.device_id)
    if device is None:
        raise SystemExit(f"unknown device {args.device_id}")
    ip = resolve_ip(cloud.user_id, device.device_id, config.device_ips)
    if not ip:
        raise SystemExit(f"could not find {device.device_id} on the LAN; set device_ips")
    client = DeviceClient(
        ip_address=ip,
        device_id=device.device_id,
        user_id=cloud.user_id,
        password=device.password,
        aes_key=device_key(device.aes_key),
    )
    if not client.connect():
        raise SystemExit(f"could not log in to {ip}:10000: {client.last_error}")
    command = " ".join(args.action)
    if command == "on":
        client.turn_on(args.brightness)
    elif command == "off":
        client.turn_off()
    else:
        attr = parse_command(command)
        if not attr:
            raise SystemExit(f"unrecognised command: {command!r}")
        client.set_attr(attr)
    client.get_attr()
    time.sleep(0.5)
    client.poll(timeout=1.5)
    print(json.dumps(client.state, indent=2))
    client.close()
    return 0


def cmd_daemon(config: Config, args) -> int:
    import paho.mqtt.client as mqtt

    from .daemon import run_daemon

    return run_daemon(config, mqtt)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="innrha", description="innr WiFi bulbs -> Home Assistant")
    parser.add_argument("-c", "--config", help="path to config.yaml")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("dump-devices", help="login to the innr cloud and dump devices")

    p_disc = sub.add_parser("discover", help="find bulbs on the LAN")
    p_disc.add_argument("--timeout", type=float, default=5.0)

    p_ctrl = sub.add_parser("control", help="control a bulb locally")
    p_ctrl.add_argument("device_id")
    p_ctrl.add_argument("action", nargs="+", help="on | off | brightness N | JSON")
    p_ctrl.add_argument("--brightness", type=int, default=None, help="with 'on'")

    sub.add_parser("daemon", help="run the MQTT bridge")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(args.config)

    if args.command == "dump-devices":
        return cmd_dump_devices(config, args)
    if args.command == "discover":
        return cmd_discover(config, args)
    if args.command == "control":
        return cmd_control(config, args)
    if args.command == "daemon":
        return cmd_daemon(config, args)
    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
