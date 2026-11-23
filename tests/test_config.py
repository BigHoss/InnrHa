from innrha.config import load_config


def test_config_reads_yaml(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "innr_username: a@b.c\n"
        "innr_password: secret\n"
        "region: EU\n"
        "mqtt_host: 10.0.0.5\n"
        "mqtt_port: 8883\n"
        "device_ips:\n"
        "  dev-1: 192.168.1.42\n"
    )
    config = load_config(path)
    assert config.innr_username == "a@b.c"
    assert config.region == "eu"
    assert config.mqtt_host == "10.0.0.5"
    assert config.mqtt_port == 8883
    assert config.device_ips == {"dev-1": "192.168.1.42"}


def test_env_overrides_yaml(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text("mqtt_host: 10.0.0.5\n")
    monkeypatch.setenv("INNRHA_MQTT_HOST", "127.0.0.1")
    config = load_config(path)
    assert config.mqtt_host == "127.0.0.1"


def test_missing_config_file_uses_defaults(tmp_path):
    config = load_config(tmp_path / "nope.yaml")
    assert config.region == "eu"
    assert config.mqtt_host == "localhost"
    assert config.innr_username == ""
