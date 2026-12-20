import json

from namesmith.rules import Rules
from namesmith.window_state import WindowState, load_window_state, save_window_state


def test_defaults_when_missing(tmp_path):
    state = load_window_state(tmp_path / "none.json")
    assert state == WindowState()


def test_round_trip(tmp_path):
    path = tmp_path / "sub" / "window.json"
    state = WindowState(rules=Rules(template="x-{n}", padding=3), folder="/photos", skip_problems=True)
    assert save_window_state(state, path)
    assert load_window_state(path) == state


def test_default_path_uses_the_data_home(isolated_home):
    assert save_window_state(WindowState(folder="/x"))
    assert (isolated_home / "window.json").exists()
    assert load_window_state().folder == "/x"


def test_broken_json(tmp_path):
    path = tmp_path / "window.json"
    path.write_text("{")
    assert load_window_state(path) == WindowState()


def test_not_a_mapping(tmp_path):
    path = tmp_path / "window.json"
    path.write_text("[1, 2]")
    assert load_window_state(path) == WindowState()


def test_bad_values_fall_back_one_by_one(tmp_path):
    path = tmp_path / "window.json"
    path.write_text(json.dumps({"rules": {"case": "shout"}, "folder": 4, "skip_problems": True}))
    state = load_window_state(path)
    assert state.rules == Rules()
    assert state.folder == ""
    assert state.skip_problems is True


def test_rules_with_wrong_types(tmp_path):
    path = tmp_path / "window.json"
    path.write_text(json.dumps({"rules": "nope", "skip_problems": "yes"}))
    state = load_window_state(path)
    assert state.rules == Rules()
    assert state.skip_problems is False


def test_save_failure_is_reported(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    assert not save_window_state(WindowState(), blocker / "window.json")


def test_to_dict():
    assert WindowState().to_dict() == {"rules": Rules().to_dict(), "folder": "", "skip_problems": False}
