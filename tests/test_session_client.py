import json

from innrha.config import Config
from innrha.session import ensure_session, session_client


def test_session_client_reuses_persisted_terminal_id(tmp_path):
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"terminal_id": "persist-1", "access_token": "tok"}))
    config = Config(innr_username="u", innr_password="p")
    cloud = session_client(config, path)
    assert cloud.terminal_id == "persist-1"
    assert cloud.access_token == "tok"


def test_session_client_creates_terminal_id_when_absent(tmp_path):
    path = tmp_path / "session.json"
    config = Config(innr_username="u", innr_password="p")
    cloud = session_client(config, path)
    assert cloud.terminal_id
    assert json.loads(path.read_text())["terminal_id"] == cloud.terminal_id


def test_ensure_session_persists_tokens(tmp_path, monkeypatch):
    path = tmp_path / "session.json"
    config = Config(innr_username="u", innr_password="p")
    cloud = session_client(config, path)

    def fake_login():
        cloud.access_token = "A"
        cloud.refresh_token = "R"
        cloud.user_id = "U"

    monkeypatch.setattr(cloud, "login", fake_login)
    ensure_session(cloud, path)
    state = json.loads(path.read_text())
    assert state["access_token"] == "A"
    assert state["user_id"] == "U"
