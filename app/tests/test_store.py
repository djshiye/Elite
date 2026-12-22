import json
import os

import pytest
from gi.repository import GLib

from elite_app.backends.store import GSettingsStore, JsonStore, find_schema, humanize
from elite_app.registry import JsonKey

from ._bridge_fixtures import spin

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


def test_elite_defaults_from_defaults_ini_where_the_override_cant_reach(schema_dir, tmp_path):
    """An extensions.gnome.org module: its schema's defaults are upstream's, Elite's are in defaults.ini."""
    from elite_app.backends.store import elite_defaults
    ini = tmp_path / "defaults.ini"
    ini.write_text("# path: /org/example/elite-test/\n# comment\n\n[/]\nicon-size=32\nside='LEFT'\nshow-icon=false\n"
                   "opacity=0.5\nicon-size-bad=1\nlabel=not-gvariant\nitems=['a', 'b']\n"
                   "[child]\nshow-icon=false\n")
    schema = find_schema("org.example.elite-test", [schema_dir])
    d = elite_defaults(str(ini), schema)
    # Only valid values that differ from the schema's own default; child sections aren't this schema's.
    assert sorted(d) == ["icon-size", "items", "show-icon", "side"]
    store = GSettingsStore(schema, defaults=d)
    # Fresh: nothing written yet, so upstream's value is a change from Elite's.
    assert sorted(store.changed_keys()) == ["icon-size", "items", "show-icon", "side"]
    # A false, 0 or "" default is Elite's too (a Variant of false is falsy in Python).
    assert store.default_value("show-icon").unpack() is False and store.default_text("show-icon") == "false"
    for key, value in d.items():
        store.settings.set_value(key, value)       # what `elite setup` writes
    assert store.changed_keys() == []
    store.set("icon-size", 40)
    assert store.changed_keys() == ["icon-size"] and store.default_text("icon-size") == "32"
    store.reset("icon-size")
    assert store.get("icon-size") == 32 and store.changed_keys() == []
    store.set("icon-size", 16)                     # upstream's default is a change here
    store.set("label", "x")
    store.reset_many(["icon-size", "label"])
    assert store.get("icon-size") == 32 and store.get("label") == "hi"
    # A file for another path, or no file, gives nothing.
    ini.write_text("# path: /org/example/other/\n[/]\nicon-size=32\n")
    assert elite_defaults(str(ini), schema) == {} and elite_defaults("", schema) == {}
    assert elite_defaults(str(tmp_path / "missing.ini"), schema) == {}
    for key in schema.list_keys():                 # the in-memory settings are shared by the tests
        store.settings.reset(key)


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


def test_a_file_already_breaking_a_rule_never_blocks_an_unrelated_setting(tmp_path):
    from elite_app.registry import JsonRule
    keys = (JsonKey("lock", "int", "Lock", default=300, min=0, max=2000),
            JsonKey("hold", "int", "Hold", default=25, min=1, max=2000),
            JsonKey("speed", "int", "Speed", default=100, min=50, max=300),
            JsonKey("tint", "color", "Tint", default="#ffffff"))
    f = tmp_path / "config.json"
    f.write_text(json.dumps({"lock": 100, "hold": 200}))      # edited by hand: hold over lock
    s = JsonStore(str(f), keys, rules=(JsonRule("hold", "below", "Hold must be shorter.", other="lock"),))
    s.set("speed", 120)                                       # not about the rule: written
    assert json.loads(f.read_text())["speed"] == 120
    with pytest.raises(ValueError, match="Hold must be shorter"):
        s.set("lock", 150)                                    # about it: still refused
    s.change([("lock", 400)], resets=["speed"])               # one write, the rule sees the result
    assert json.loads(f.read_text()) == {"lock": 400, "hold": 200, "speed": 100}
    with pytest.raises(ValueError, match="colour"):
        s.set("tint", "red; x")
    s.set("tint", "rgba(1, 2, 3, 0.5)")


def test_a_setting_of_a_module_that_is_off_never_turns_it_on(tmp_path):
    """Fedora Glass's own command turns Fedora Glass on: it runs after a change only while the module is on, and
    for what changed meanwhile once it is."""
    ran, f, note, on = tmp_path / "ran", tmp_path / "settings.json", tmp_path / "state/waits.json", [False]

    def store():
        s = JsonStore(str(f), KEYS, apply=("touch", str(ran)), turns_on=("targets", "glass"))
        s.follow(lambda: on[0], note)
        return s
    s = store()
    s.set("frost", 0.3)
    assert not spin(ran.exists, 1.0) and json.loads(f.read_text())["frost"] == 0.3
    s.catch_up()
    assert not spin(ran.exists, 1.0) and json.loads(note.read_text()) == {"frost": None}
    on[0] = True
    s = store()                                      # another Elite, started later
    s.catch_up()
    assert spin(ran.exists) and not note.exists()
    ran.unlink()
    s.catch_up()
    assert not spin(ran.exists, 1.0)                 # nothing waits
    s.set("frost", 0.4)
    assert spin(ran.exists)
    # Off, because its own settings leave that part out: the command doesn't turn it on, and does the rest.
    ran.unlink()
    f.write_text(json.dumps({"frost": 0.4, "targets": {"glass": False}}))
    on[0] = False
    s = store()
    s.set("frost", 0.5)
    assert spin(ran.exists)


def test_closing_lets_the_command_end_without_anyone_to_read_what_it_says(tmp_path):
    """Its last words into a closed pipe would stop it half way."""
    f, ran = tmp_path / "settings.json", tmp_path / "ran"
    s = JsonStore(str(f), KEYS, apply=("sh", "-c", f"sleep 0.3; echo oh dear >&2 && touch '{ran}'"))
    s.set("frost", 0.3)
    said = []
    s.connect("problem", lambda _s, text: said.append(text))
    s.finish()
    assert spin(ran.exists) and said == []
    s.finish()                                       # nothing left to do
