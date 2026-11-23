from innrha.cloud import build_login_body, build_headers, parse_device


def test_login_body_hashes_password_with_md5():
    body = build_login_body(
        username="a@b.c",
        password="secret",
        terminal_id="term123",
        country_key="region:Netherlands",
    )
    # md5("secret")
    assert body["password"] == "5ebe2294ecd0e0f08eab7690d2a6ee69"
    assert body["username"] == "a@b.c"
    assert body["packName"] == "com.innr.lcng"
    assert body["countryKey"] == "region:Netherlands"
    assert body["terminalId"] == "term123"


def test_headers_carry_innr_tenant_app_id():
    headers = build_headers(token=None, user_id=None)
    assert headers["appId"] == "1260140618008576002"
    assert headers["terminal"] == "app"
    assert headers["X-Requested-With"] == "com.innr.lcng"
    assert "token" not in headers
    assert "owner" not in headers


def test_headers_include_token_and_owner_when_known():
    headers = build_headers(token="tok", user_id="uid")
    assert headers["token"] == "tok"
    assert headers["owner"] == "uid"


def test_parse_device_extracts_key_password_and_ip():
    device = parse_device(
        {
            "id": "dev-1",
            "name": "Living room",
            "mac": "AABBCCDDEEFF",
            "modelId": "innr.light.WRF764",
            "password": "devpass",
            "aesKey": ["abcdef0123456789"],
            "parentId": "gw-1",
            "properties": {"ipAddress": "192.168.1.42"},
        }
    )
    assert device.device_id == "dev-1"
    assert device.name == "Living room"
    assert device.aes_key == "abcdef0123456789"
    assert device.password == "devpass"
    assert device.ip_address == "192.168.1.42"
    assert device.parent_id == "gw-1"
    assert device.model_id == "innr.light.WRF764"


def test_parse_device_handles_missing_optional_fields():
    device = parse_device({"id": "dev-2", "name": "x"})
    assert device.aes_key is None
    assert device.ip_address is None
    assert device.password is None
