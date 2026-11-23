import json

from innrha.bridge import (
    build_discovery_payload,
    build_state_payload,
    parse_command,
)


def test_state_payload_shape():
    payload = build_state_payload({"OnOff": 1, "Dimming": 60})
    assert payload == {"state": "on", "brightness": 60}


def test_state_payload_off():
    assert build_state_payload({"OnOff": 0})["state"] == "off"


def test_discovery_payload_is_mqtt_light_config():
    payload = build_discovery_payload(
        device_id="dev-1",
        name="Living room",
        state_topic="innr/dev-1/state",
        command_topic="innr/dev-1/set",
        availability_topic="innr/dev-1/availability",
        unique_id="innr_dev_1",
        supports_brightness=True,
        supports_color_temp=False,
    )
    assert payload["unique_id"] == "innr_dev_1"
    assert payload["name"] == "Living room"
    assert payload["brightness"] is True
    assert "color_temp" not in payload
    assert payload["command_topic"] == "innr/dev-1/set"
    assert payload["availability_topic"] == "innr/dev-1/availability"


def test_parse_command_on_off():
    assert parse_command("ON") == {"OnOff": 1}
    assert parse_command("off") == {"OnOff": 0}
    assert parse_command("toggle") == {"OnOff": 1}


def test_parse_command_brightness():
    assert parse_command("brightness 80") == {"Dimming": 80}


def test_parse_command_brightness_clamps():
    assert parse_command("brightness 200") == {"Dimming": 100}
    assert parse_command("brightness -5") == {"Dimming": 0}


def test_parse_command_json_payload():
    assert parse_command(json.dumps({"OnOff": 1, "Dimming": 20})) == {"OnOff": 1, "Dimming": 20}


def test_parse_command_unknown_returns_none():
    assert parse_command("explode") is None
