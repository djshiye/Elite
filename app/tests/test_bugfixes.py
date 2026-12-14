"""App bugs found in the December 2026 bug hunt: each test failed before its fix."""

import json
from unittest import mock

import pytest

from elite_app import security
from elite_app.backends import shell as shell_backend
from elite_app.backends.store import JsonStore
from elite_app.registry import ManifestError, _json_settings, load_presentation


def wheelguard_store(path):
    spec = _json_settings(load_presentation()["wheelguard"]["json_settings"], "wheelguard", frozenset(), ())
    return JsonStore(str(path), spec.keys, spec.lock, (), spec.hidden, None, spec.rules)


def wheelguard_accepts(cfg: dict) -> bool:
    """Wheelguard's own rules (vendor/wheelguard/wheelguard/config.py normalize(), and config.rs)."""
    full = {"lock_ms": 300, "pre_ms": 60, "hold_ms": 25, "debounce_ms": 0, **cfg}
    return (0 < full["hold_ms"] < full["lock_ms"] and 0 <= full["pre_ms"] <= full["lock_ms"]
            and (full["debounce_ms"] == 0 or 10 <= full["debounce_ms"] <= 150))


@pytest.mark.parametrize("key,value", [("hold_ms", 0), ("lock_ms", 20), ("debounce_ms", 5), ("pre_ms", 1500)])
def test_elite_never_writes_a_wheelguard_file_wheelguard_rejects(tmp_path, key, value):
    f = tmp_path / "config.json"
    f.write_text(json.dumps({"mouse": "my-mouse", "lock_ms": 300}))
    s = wheelguard_store(f)
    with pytest.raises(ValueError):
        s.set(key, value)
    data = json.loads(f.read_text())
    assert data == {"mouse": "my-mouse", "lock_ms": 300}        # untouched
    assert wheelguard_accepts(data)


def test_wheelguard_values_it_accepts_still_save(tmp_path):
    f = tmp_path / "config.json"
    s = wheelguard_store(f)
    for key, value in (("debounce_ms", 0), ("debounce_ms", 10), ("lock_ms", 1000), ("pre_ms", 1000),
                       ("hold_ms", 999)):
        s.set(key, value)
    assert wheelguard_accepts(json.loads(f.read_text()))


def test_resetting_wheelguard_goes_in_one_write(tmp_path):
    # Key by key, putting lock_ms back to 300 first would leave hold_ms 900 above it, and be refused.
    f = tmp_path / "config.json"
    f.write_text(json.dumps({"lock_ms": 1000, "pre_ms": 800, "hold_ms": 900}))
    s = wheelguard_store(f)
    with pytest.raises(ValueError):
        s.reset("lock_ms")
    s.reset_many(["lock_ms", "pre_ms", "hold_ms"])
    data = json.loads(f.read_text())
    assert (data["lock_ms"], data["pre_ms"], data["hold_ms"]) == (300, 60, 25)
    # ... and Undo puts them back together.
    s.set_many([("lock_ms", 1000), ("pre_ms", 800), ("hold_ms", 900)])
    assert json.loads(f.read_text()) == {"lock_ms": 1000, "pre_ms": 800, "hold_ms": 900}


def test_rules_must_name_known_keys():
    base = {"path": "~/.config/x.json", "keys": [{"key": "a", "type": "int"}]}
    with pytest.raises(ManifestError):
        _json_settings(dict(base, rules=[{"key": "a", "below": "nope", "message": "m"}]), "t", frozenset(), ())
    with pytest.raises(ManifestError):
        _json_settings(dict(base, rules=[{"key": "a", "message": "m"}]), "t", frozenset(), ())


def test_a_settings_file_set_aside_as_damaged_is_not_replaced(tmp_path):
    # Fedora Glass renames a damaged settings.json to settings.json.damaged and waits for a repair.
    f = tmp_path / "settings.json"
    (tmp_path / "settings.json.damaged").write_text("{ not json")
    from elite_app.registry import JsonKey
    s = JsonStore(str(f), (JsonKey("tint_strength", "double", "Tint", default=0.2, min=0, max=1),), lock=True)
    assert not s.available and "damaged" in s.problem_text
    with pytest.raises(OSError):
        s.set("tint_strength", 0.1)
    assert not f.exists()


def test_a_missing_settings_file_is_fine(tmp_path):
    from elite_app.registry import JsonKey
    s = JsonStore(str(tmp_path / "settings.json"), (JsonKey("on", "bool", "On", default=True),))
    assert s.available
    s.set("on", False)
    assert json.loads((tmp_path / "settings.json").read_text()) == {"on": False}


def test_qt_without_glib_is_refused():
    env = {"QT_NO_GLIB": "1"}
    assert "QT_NO_GLIB" in security.harden_environment(env)
    assert "QT_NO_GLIB" not in env


def test_systemctl_failing_with_no_message_is_a_sentence():
    proc = mock.Mock()
    proc.communicate_utf8.return_value = (True, None, "  \n")
    proc.get_exit_status.return_value = 1
    backend = shell_backend.ShellBackend.__new__(shell_backend.ShellBackend)
    with mock.patch.object(shell_backend.Gio.Subprocess, "new", return_value=proc), \
            pytest.raises(RuntimeError, match="systemctl failed"):
        backend.set_unit("wheelguard.service", True)


def test_clicklock_never_is_offered_and_1_to_9_refused(tmp_path):
    # Wheelguard takes clicklock_max_s 0 ("never") or 10-3600.
    f = tmp_path / "config.json"
    f.write_text(json.dumps({"clicklock_max_s": 0}))
    s = wheelguard_store(f)
    assert s.get("clicklock_max_s") == 0
    s.set("clicklock_max_s", 0)
    s.set("clicklock_max_s", 10)
    with pytest.raises(ValueError):
        s.set("clicklock_max_s", 5)
    assert json.loads(f.read_text())["clicklock_max_s"] == 10
