import json

from innrha.session import clear_state, get_terminal_id, load_session, store_session


def test_terminal_id_is_persisted(tmp_path):
    path = tmp_path / "session.json"
    first = get_terminal_id(path=path)
    second = get_terminal_id(path=path)
    assert first == second
    assert path.exists()


def test_store_and_load_session(tmp_path):
    path = tmp_path / "session.json"
    store_session("term1", "access", "refresh", "user1", path)
    state = load_session(path)
    assert state["terminal_id"] == "term1"
    assert state["access_token"] == "access"
    assert state["refresh_token"] == "refresh"
    assert state["user_id"] == "user1"


def test_clear_state_removes_file(tmp_path):
    path = tmp_path / "session.json"
    store_session("t", "a", "r", "u", path)
    clear_state(path)
    assert not path.exists()


def test_corrupt_state_file_is_ignored(tmp_path):
    path = tmp_path / "session.json"
    path.write_text("{not json")
    assert load_session(path) == {}
