import json
import os

import pytest
from gi.repository import GLib

from elite_app.backends.store import GSettingsStore, JsonStore, find_schema, humanize
from elite_app.registry import JsonKey


@pytest.fixture
def gstore(schema_dir):
    schema = find_schema("org.example.elite-test", [schema_dir])
    assert schema is not None
    return GSettingsStore(schema, hidden=frozenset({"internal"}))


def test_specs_follow_the_schema(gstore):
    specs = {s.key: s for s in gstore.specs()}
    assert "internal" not in specs and "old-size" not in specs  # hidden, deprecated
    assert specs["show-icon"].kind == "bool" and specs["show-icon"].title == "Show the icon"
    assert (specs["icon-size"].kind, specs["icon-size"].min, specs["icon-size"].max) == ("int", 8, 64)
    assert specs["opacity"].kind == "double" and specs["opacity"].max == 1
    assert specs["side"].kind == "choice" and specs["side"].choices == (("LEFT", "Left"), ("Right", "Right"))
    assert specs["tint"].kind == "color" and specs["label"].kind == "string"
    assert specs["items"].kind == "strv" and specs["map"].kind == "variant"


def test_set_reset_and_changed(gstore):
    assert gstore.changed_keys() == []
    gstore.set("icon-size", 32)
    assert gstore.get("icon-size") == 32 and gstore.changed_keys() == ["icon-size"]
    with pytest.raises(ValueError):
        gstore.set("icon-size", 999)
    gstore.set("map", GLib.Variant("a{si}", {"a": 1}))
    gstore.reset("icon-size")
    gstore.reset("map")
    assert gstore.get("icon-size") == 16 and gstore.changed_keys() == []


def test_humanize():
    assert humanize("show-apps_icon") == "Show apps icon"
    assert humanize("BOTTOM") == "Bottom"


KEYS = (JsonKey("frost", "double", "Frost", default=0.45, min=0, max=1),
        JsonKey("scheme", "choice", "Style", default="auto", choices=(("auto", "Auto"), ("dark", "Dark"))),
        JsonKey("on", "bool", "On", default=True))


def test_json_store_keeps_unknown_keys_and_is_atomic(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"frost": 0.2, "theirs": {"x": 1}}))
    os.chmod(f, 0o600)
    s = JsonStore(str(f), KEYS, lock=True)
    assert s.get("frost") == 0.2 and s.get("scheme") == "auto"
    s.set("scheme", "dark")
    data = json.loads(f.read_text())
    assert data == {"frost": 0.2, "scheme": "dark", "theirs": {"x": 1}}
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert sorted(s.changed_keys()) == ["frost", "scheme"]
    s.reset("frost")
    assert json.loads(f.read_text())["frost"] == 0.45
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


@pytest.mark.parametrize("key,value", [("frost", 2), ("frost", "x"), ("scheme", "neon"), ("on", 1),
                                       ("frost", float("nan"))])
def test_json_store_refuses_bad_values(tmp_path, key, value):
    s = JsonStore(str(tmp_path / "s.json"), KEYS)
    with pytest.raises(ValueError):
        s.set(key, value)


def test_json_store_refuses_damaged_or_linked_files(tmp_path):
    f = tmp_path / "s.json"
    f.write_text("[1, 2]")
    s = JsonStore(str(f), KEYS)
    assert not s.available
    with pytest.raises(OSError):
        s.set("on", False)
    assert f.read_text() == "[1, 2]"
    target = tmp_path / "elsewhere.json"
    target.write_text("{}")
    link = tmp_path / "l.json"
    link.symlink_to(target)
    s = JsonStore(str(link), KEYS)
    assert not s.available


def test_bookkeeping_writes_are_not_changes(gstore):
    """Extensions write keys back with their default value, and write their own hidden state keys."""
    gstore.settings.set_value("icon-size", gstore.settings.get_default_value("icon-size"))
    gstore.settings.set_boolean("internal", True)          # hidden: internal bookkeeping
    gstore.settings.set_int("old-size", 5)                 # hidden: deprecated
    assert gstore.changed_keys() == []
    assert gstore.is_default("icon-size")
    gstore.settings.reset("icon-size")
    gstore.settings.reset("internal")
    gstore.settings.reset("old-size")


def test_json_defaults_come_from_the_shipped_file(tmp_path):
    """For app modules, Elite's defaults are the settings file it installs, not upstream's."""
    shipped = tmp_path / "defaults.json"
    shipped.write_text(json.dumps({"frost": 0.8, "scheme": "dark"}))
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"frost": 0.8, "scheme": "dark"}))     # as elite setup copies it
    s = JsonStore(str(f), KEYS, defaults_file=str(shipped))
    assert s.changed_keys() == []
    s.set("frost", 0.3)
    assert s.changed_keys() == ["frost"]
    s.reset("frost")
    assert json.loads(f.read_text())["frost"] == 0.8               # back to the shipped value
    assert s.get("on") is True                                      # not in the file: presentation default
