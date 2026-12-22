"""Modules as QML gets them: the three wording layers, ranges, choices, Dash to Panel's per-screen keys.

GSettings runs on the in-memory backend (conftest) and JSON settings live in a temp config folder.
"""

from __future__ import annotations

import json

import pytest
from gi.repository import Gio, GLib

from elite_app.backends.store import GSettingsStore, find_schema, open_store
from elite_app.bridge import modules as bm
from elite_app.bridge.modules import ModuleModel, PerMonitor, credit, normalize_version, screen_ids, typeset
from elite_app.bridge.variants import ValueMismatch
from elite_app.registry import load_presentation, parse_manifest

from ._bridge_fixtures import MODULES, compile_schemas, spin

TEST_SCHEMA = """<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <enum id="org.example.elite-bridge.side">
    <value value="0" nick="LEFT"/>
    <value value="1" nick="RIGHT"/>
  </enum>
  <schema id="org.example.elite-bridge" path="/org/example/elite-bridge/">
    <key name="show-name" type="b"><default>true</default><summary>Don't show the app's name</summary></key>
    <key name="count" type="i"><range min="0" max="10"/><default>3</default><summary>How many</summary></key>
    <key name="mode" type="i"><range min="0" max="2"/><default>1</default><summary>Mode</summary></key>
    <key name="odd" type="i"><range min="0" max="2"/><default>1</default><summary>Odd</summary></key>
    <key name="partial" type="i"><range min="0" max="2"/><default>1</default><summary>Partial</summary></key>
    <key name="speed" type="d"><range min="0" max="1"/><default>0.5</default><summary>Speed</summary></key>
    <key name="side" enum="org.example.elite-bridge.side"><default>'RIGHT'</default><summary>Side</summary></key>
    <key name="apps" type="as"><default>[]</default><summary>Apps</summary></key>
    <key name="helper" type="s"><default>''</default><summary>Helper app</summary></key>
    <key name="accels" type="as"><default>['&lt;Super&gt;v']</default><summary>Shortcut</summary></key>
    <key name="map" type="a{si}"><default>{}</default><summary>Map</summary></key>
    <key name="pair" type="(bs)"><default>(false, '#ffffff')</default><summary>Pair</summary></key>
    <key name="blob" type="a{sv}"><default>{}</default><summary>Blob</summary></key>
    <key name="dropped" type="b"><default>false</default><summary>Dropped</summary></key>
    <key name="hidden-key" type="b"><default>false</default><summary>Hidden</summary></key>
  </schema>
</schemalist>
"""

MANIFEST = {"id": "bridge-test", "name": "Bridge Test", "summary": "It's a test module", "origin": "third-party",
            "version": "v12", "authors": ["Ada Lovelace (@ada)", "Bridge Test contributors"],
            "homepage": "https://example.org/bridge-test", "settings_ui": "extension-prefs",
            "extension": {"uuid": "bridge-test@example.org", "schemas": ["org.example.elite-bridge"], "prefs": True}}

PRES = {"accent": "#112233", "group": "Panel", "tile": ["#112233", "#445566"], "order": 4,
        "hidden": ["hidden-key"], "groups": [{"title": "Main", "keys": ["side", "count", "show-name"]}],
        "drop": ["dropped"], "percentDoubles": True,
        "rows": {
            "count": {"title": "Count", "unit": "<b>"},           # a unit that isn't one: ignored
            "side": {"choices": {"LEFT": "Left edge"}},
            "apps": {"items": "apps", "ordered": True, "addLabel": "Add an app"},
            "show-name": {"items": "apps", "noneLabel": "None"},  # items only on lists and texts
            "helper": {"items": "apps", "noneLabel": "The app's website"},
            "ghost": {"title": "Not in the schema"},
        }}

GENERATED = {"bridge-test": {"schema": "org.example.elite-bridge", "rows": {
    "count": {"title": "Generated count", "subtitle": "From the prefs window", "min": 5, "max": 8, "unit": "px"},
    "mode": {"kind": "choice", "choices": [[0, "Off"], [1, "Some"], [2, "All"]], "title": "Mode it's in"},
    "odd": {"kind": "choice", "choices": [[0, "A"], [5, "B"]]},
    "partial": {"kind": "choice", "choices": [[0, "Off"], [2, "All"]]},
    "side": {"choices": [["LEFT", "Left side"], ["RIGHT", "Right side"]]},
    "accels": {"shortcut": True, "title": "Shortcut"},
    "ghost": {"title": "Not in the schema"},
}}}


@pytest.fixture(scope="module")
def schemas(tmp_path_factory):
    return compile_schemas(tmp_path_factory.mktemp("ext-schemas"), {"org.example.elite-bridge.gschema.xml": TEST_SCHEMA})


def _fresh(schema):
    s = Gio.Settings.new_full(schema, None, None)
    for k in schema.list_keys():
        s.reset(k)
    return s


@pytest.fixture
def test_module(schemas):
    schema = find_schema("org.example.elite-bridge", [schemas])
    settings = _fresh(schema)
    m = parse_manifest(MANIFEST, "test", {"bridge-test": PRES})
    yield m, GSettingsStore(schema, m.settings.hidden, m.settings.groups), settings
    _fresh(schema)


def _model(m, store, generated=GENERATED):
    return ModuleModel(m, store, PRES, generated, "50")


def test_layers_in_order(test_module):
    m, store, _ = test_module
    model = _model(m, store)
    rows = {r["key"]: r for r in model.rows}
    assert "ghost" not in rows and "dropped" not in rows and "hidden-key" not in rows
    count = rows["count"]
    # Hand-written wins over generated, generated over the schema; the bad unit is ignored.
    assert (count["title"], count["subtitle"], count["unit"]) == ("Count", "From the prefs window", "px")
    # The generated range is narrower than the schema's and leaves out the default (3): widened.
    assert (count["min"], count["max"], count["default"]) == (3, 8, 3)
    assert rows["mode"]["kind"] == "choice" and rows["mode"]["choices"] == [[0, "Off"], [1, "Some"], [2, "All"]]
    assert rows["mode"]["title"] == "Mode it’s in"            # typographic apostrophe in words people read
    assert rows["odd"]["kind"] == "int"                       # a list with values the key refuses is ignored
    assert rows["partial"]["choices"] == [[0, "Off"], [2, "All"], [1, "1"]]  # the default joins the list
    assert rows["side"]["choices"] == [["LEFT", "Left edge"], ["RIGHT", "Right side"]]
    assert rows["apps"]["items"] == "apps" and rows["apps"]["ordered"] is True
    assert rows["apps"]["addLabel"] == "Add an app"
    assert "items" not in rows["show-name"] and "noneLabel" not in rows["show-name"]
    assert rows["helper"]["items"] == "apps" and rows["helper"]["noneLabel"] == "The app’s website"
    assert rows["speed"]["percent"] is True and rows["accels"]["shortcut"] is True
    assert rows["show-name"]["title"] == "Don’t show the app’s name"
    assert rows["map"]["kind"] == "variant" and rows["map"]["type"] == "a{si}" and rows["map"]["default"] == {}
    assert rows["pair"]["default"] == [False, "#ffffff"]
    assert isinstance(rows["blob"]["default"], str)           # no plain form: GVariant text


def test_range_includes_the_current_value(test_module):
    m, store, settings = test_module
    settings.set_int("count", 10)                              # set elsewhere, above the generated max
    row = _model(m, store).row("count")
    assert (row["min"], row["max"]) == (3, 10)


def test_sections_and_card(test_module):
    m, store, _ = test_module
    q = _model(m, store).to_qml()
    assert q["sections"][0]["title"] == "Main" and q["sections"][0]["curated"] is True
    assert [r["key"] for r in q["sections"][0]["rows"]] == ["side", "count", "show-name"]
    assert [s["title"] for s in q["sections"][1:]] == ["Other settings"]
    assert q["sections"][1]["curated"] is False
    assert set(q) == {"id", "uuid", "name", "summary", "group", "version", "credit", "homepage", "origin", "tile",
                      "settingsUi", "hasPrefs", "appName", "sections", "settingCount", "allCount", "available",
                      "problem", "curated"}
    assert (q["id"], q["group"], q["version"], q["tile"]) == ("bridge-test", "Panel", "12", ["#112233", "#445566"])
    assert q["credit"] == "By Ada Lovelace and contributors" and q["summary"] == "It’s a test module"
    assert q["settingCount"] == q["allCount"] == 13 and q["curated"] is True and q["available"] is True


def test_values_and_writes(test_module):
    m, store, settings = test_module
    model = _model(m, store)
    model.set("count", 4.0)                                    # JavaScript numbers are floats
    model.set("mode", 2.0)
    model.set("apps", ["b.desktop", "a.desktop"])
    model.set("map", {"a": 2.0})
    model.set("pair", [True, "#000000"])
    model.set("blob", "{'k': <1>}")
    assert settings.get_int("count") == 4 and settings.get_int("mode") == 2
    assert settings.get_strv("apps") == ["b.desktop", "a.desktop"]
    assert settings.get_value("map").unpack() == {"a": 2}
    assert model.value("pair") == [True, "#000000"] and model.variant_text("blob") == "{'k': <1>}"
    model.set_variant_text("blob", "{'k': <'two'>}")
    assert settings.get_value("blob").unpack() == {"k": "two"}
    model.reset("count")
    assert model.value("count") == 3


@pytest.mark.parametrize("key,value,sentence", [
    ("count", 9, "That value is out of range."),            # the schema allows 9; the row's range doesn't
    ("count", 1.5, "Expected a whole number."),
    ("show-name", 1, "Expected on or off."),
    ("side", "MIDDLE", "Not one of the choices."),
    ("mode", True, "Not one of the choices."),
    ("apps", "a.desktop", "Expected a list of text."),
    ("map", {"a": "x"}, "Expected a number."),
    ("pair", [True], "Expected 2 values together."),
    ("ghost", 1, "That setting isn’t here."),
    ("dropped", True, "That setting isn’t here."),
])
def test_refused_values(test_module, key, value, sentence):
    m, store, settings = test_module
    with pytest.raises(ValueMismatch) as err:
        _model(m, store).set(key, value)
    assert str(err.value) == sentence
    assert all(settings.get_user_value(k) is None for k in ("count", "show-name", "side", "mode", "apps", "map", "pair"))


def test_bad_variant_text(test_module):
    m, store, _ = test_module
    with pytest.raises(ValueMismatch, match="Check brackets"):
        _model(m, store).set_variant_text("blob", "{'k'")


def test_without_generated_wording(test_module):
    m, store, _ = test_module
    rows = {r["key"]: r for r in _model(m, store, generated={}).rows}
    assert rows["count"]["title"] == "Count" and (rows["count"]["min"], rows["count"]["max"]) == (0, 10)
    assert rows["mode"]["kind"] == "int" and rows["side"]["choices"] == [["LEFT", "Left edge"], ["RIGHT", "Right"]]


# ---------------------------------------------------------------- Dash to Panel's per-screen keys
@pytest.fixture
def dash_to_panel(schemas):
    schema = find_schema("org.gnome.shell.extensions.dash-to-panel", [schemas])
    if schema is None:
        pytest.skip("Dash to Panel's schema isn't vendored here")
    settings = _fresh(schema)
    pres = load_presentation()
    data = json.loads((MODULES / "dash-to-panel/module.json").read_text(encoding="utf-8"))
    m = parse_manifest(data, "dash-to-panel", pres)
    store = GSettingsStore(schema, m.settings.hidden, m.settings.groups)
    yield ModuleModel(m, store, pres["dash-to-panel"], bm.load_generated(), "50"), settings
    _fresh(schema)


def test_per_screen_rows(dash_to_panel):
    model, _ = dash_to_panel
    first = model.sections[0]
    assert first["title"] == "Panel"
    assert [r["key"] for r in first["rows"][:2]] == ["panel-positions", "panel-sizes"]
    pos, size = first["rows"][0], first["rows"][1]
    assert pos["kind"] == "choice" and [c[0] for c in pos["choices"]] == ["TOP", "BOTTOM", "LEFT", "RIGHT"]
    assert (size["kind"], size["min"], size["max"], size["unit"]) == ("int", 16, 128, "px")
    assert (pos["default"], size["default"]) == ("BOTTOM", 48)
    keys = {r["key"] for r in model.rows}
    assert not keys & {"panel-position", "panel-size", "primary-monitor"}


def test_per_screen_read_tolerates_damage(dash_to_panel):
    model, s = dash_to_panel
    assert (model.value("panel-positions"), model.value("panel-sizes")) == ("BOTTOM", 48)
    s.set_string("panel-sizes", '{"DP-1": 36, "HDMI-1": 40}')
    s.set_string("panel-positions", '{"DP-1": "MIDDLE", "HDMI-1": "LEFT"}')
    assert (model.value("panel-positions"), model.value("panel-sizes")) == ("LEFT", 36)
    assert model.adapters["panel-sizes"].mixed() is True
    for broken in ("not json", "[1, 2]", '{"DP-1": 5}', '{"DP-1": true}', "{" * 70000):
        s.set_string("panel-sizes", broken)
        assert model.value("panel-sizes") == 48               # falls back to panel-size, as Dash to Panel does
    s.set_int("panel-size", 64)
    assert model.value("panel-sizes") == 64


def test_per_screen_write_is_one_change(dash_to_panel):
    model, s = dash_to_panel
    s.set_string("panel-sizes", '{"DP-1": 36, "HDMI-1": 40}')
    spin()
    events = []
    handler = s.connect("change-event", lambda _s, _keys, n: events.append(n) or False)
    model.set("panel-sizes", 56.0)
    spin(lambda: events)
    s.disconnect(handler)
    assert events == [2]                                       # both keys in one change set
    assert json.loads(s.get_string("panel-sizes")) == {"DP-1": 56, "HDMI-1": 56}
    assert s.get_int("panel-size") == 56 and model.value("panel-sizes") == 56
    model.set("panel-positions", "TOP")
    assert json.loads(s.get_string("panel-positions")) == {} and s.get_string("panel-position") == "TOP"
    assert model.value("panel-positions") == "TOP"
    with pytest.raises(ValueMismatch, match="out of range"):
        model.set("panel-sizes", 500)
    with pytest.raises(ValueMismatch, match="Not one of the choices"):
        model.set("panel-positions", "MIDDLE")
    model.reset("panel-sizes")
    assert s.get_user_value("panel-sizes") is None and s.get_user_value("panel-size") is None
    assert model.row_for_source("panel-size") == "panel-sizes" and model.row_for_source("panel-position") == "panel-positions"


def _screen(connector, vendor, serial, primary=False):
    """One logical monitor as Mutter's GetCurrentState lists it: (x, y, scale, transform, primary, monitors, props)."""
    return (0, 0, 1.0, 0, primary, [(connector, vendor, "Model", serial)], {})


def test_screens_are_named_as_dash_to_panel_names_them():
    # panelSettings.js setMonitorsInfo: vendor-serial; the connector when two share that; else the index.
    assert screen_ids([_screen("DP-1", "ACM", "1001", True), _screen("DP-2", "GSM", "0x01")]) == [
        ("ACM-1001", 0, True), ("GSM-0x01", 1, False)]
    assert screen_ids([_screen("DP-1", "DEL", "123"), _screen("DP-2", "DEL", "123", True)]) == [
        ("DEL-123", 0, False), ("DP-2", 1, True)]
    assert screen_ids([_screen("eDP-1", "", ""), _screen("", "DEL", "9"), _screen("", "DEL", "9")]) == [
        ("0", 0, False), ("DEL-9", 1, False), ("2", 2, False)]
    assert screen_ids([("damaged",), None]) == [("0", 0, False), ("1", 1, False)]
    assert screen_ids(None) == []


def test_per_screen_rows_show_the_primary_screen(dash_to_panel):
    model, s = dash_to_panel
    ad = model.adapters["panel-sizes"]
    model.screens.connected = [("GSM-111", 0, False), ("SAM-222", 1, True)]
    try:
        s.set_string("panel-sizes", '{"GSM-111": 40, "SAM-222": 52}')
        assert model.value("panel-sizes") == 52 and ad.mixed() is True         # this screen's, not the first
        s.set_string("panel-sizes", '{"0": 40, "1": 36}')                      # index keys, as before ids
        assert model.value("panel-sizes") == 36
        s.set_string("panel-sizes", '{"OTHER-1": 40, "DP-9": 36}')             # another computer's screens
        s.set_int("panel-size", 44)
        assert model.value("panel-sizes") == 44 and ad.mixed() is False         # Dash to Panel's fallback
        s.set_string("panel-sizes", '{"GSM-111": 40, "SAM-222": 52}')
        model.set("panel-sizes", 60)                                            # every screen, one value
        assert json.loads(s.get_string("panel-sizes")) == {"GSM-111": 60, "SAM-222": 60}
        assert model.value("panel-sizes") == 60 and ad.mixed() is False
        model.screens.connected = [("GSM-111", 0, True)]
        assert model.refresh_screen_defaults() == ["panel-positions", "panel-sizes"]
        assert model.row("panel-sizes")["default"] == 48                        # the schema's, for this screen
    finally:
        model.screens.connected = []


def test_shortcuts_keep_their_text_copy(dash_to_panel):
    # Dash to Panel's own window shows "shortcut-text"; Elite writes it with the shortcut, as that window does.
    model, s = dash_to_panel
    keys = {r["key"] for r in model.rows}
    assert {"shortcut", "intellihide-key-toggle"} <= keys and not keys & {"shortcut-text", "intellihide-key-toggle-text"}
    model.set("shortcut", ["<Super>w", "<Super>e"])
    assert s.get_strv("shortcut") == ["<Super>w", "<Super>e"] and s.get_string("shortcut-text") == "<Super>w"
    model.set("intellihide-key-toggle", [])
    assert s.get_strv("intellihide-key-toggle") == [] and s.get_string("intellihide-key-toggle-text") == ""
    model.reset("shortcut")
    assert s.get_user_value("shortcut") is None and s.get_user_value("shortcut-text") is None


def test_ranges_are_dash_to_panels_own(dash_to_panel):
    # Dash to Panel stores its corner radius as 0 to 5 and draws 4 px a step (class br4 to br20): a
    # pixel slider to 24 wrote values it squares off. Its spacing goes to 32 px and its border 1 to 10.
    model, s = dash_to_panel
    rows = {r["key"]: r for r in model.rows}
    radius = rows["global-border-radius"]
    assert radius["kind"] == "choice" and radius["choices"] == [[0, "None"], [1, "4 px"], [2, "8 px"], [3, "12 px"],
                                                                 [4, "16 px"], [5, "20 px"]], radius
    assert [(rows[k]["min"], rows[k]["max"]) for k in ("appicon-margin", "appicon-padding", "panel-top-bottom-padding",
                                                        "trans-border-width")] == [(0, 32), (0, 32), (0, 32), (1, 10)]
    model.set("global-border-radius", 3)
    assert s.get_int("global-border-radius") == 3


def test_per_monitor_needs_a_valid_fallback(schemas):
    schema = find_schema("org.gnome.shell.extensions.dash-to-panel", [schemas])
    if schema is None:
        pytest.skip("Dash to Panel's schema isn't vendored here")
    store = GSettingsStore(schema)
    ad = PerMonitor(store, "panel-sizes", {"kind": "int", "fallback": "no-such-key", "min": 16, "max": 128})
    assert ad.fallback == "" and ad.sources == ("panel-sizes",) and ad.value() == 48


# ---------------------------------------------------------------- an app module's JSON settings
JSON_PRES = {"json_settings": {"path": "~/.config/elite-bridge-test/settings.json", "keys": [
    {"key": "frost", "type": "double", "title": "Frost", "default": 0.45, "min": 0, "max": 1, "group": "Look"},
    {"key": "scheme", "type": "choice", "title": "Style", "default": "auto", "choices": [["auto", "Auto"], ["dark", "Dark"]],
     "group": "Look"},
    {"key": "lock_ms", "type": "int", "title": "Lock time", "default": 250, "min": 0, "max": 1000, "group": "Clicks"},
]}, "percentDoubles": True, "appName": "Bridge Test App", "rows": {"lock_ms": {"unit": "ms"}}}


def test_json_module(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "elite-bridge-test").mkdir()
    f = tmp_path / "elite-bridge-test/settings.json"
    f.write_text(json.dumps({"frost": 0.2, "scheme": "neon", "theirs": 1}))
    m = parse_manifest({"id": "bridge-app", "name": "Bridge App", "origin": "own", "settings_ui": "app"}, "t",
                       {"bridge-app": JSON_PRES})
    model = ModuleModel(m, open_store(m), JSON_PRES, {}, "50")
    q = model.to_qml()
    assert [s["title"] for s in q["sections"]] == ["Look", "Clicks"] and all(s["curated"] for s in q["sections"])
    assert q["allCount"] == 0 and "curated" not in q and q["appName"] == "Bridge Test App" and q["credit"] == "By Dino"
    rows = {r["key"]: r for r in model.rows}
    assert rows["frost"]["percent"] is True and rows["lock_ms"]["unit"] == "ms"
    assert rows["scheme"]["choices"][-1] == ["neon", "neon"]   # a value from elsewhere still shows as itself
    model.set("lock_ms", 300.0)
    model.set("scheme", "dark")
    data = json.loads(f.read_text())
    assert data == {"frost": 0.2, "scheme": "dark", "lock_ms": 300, "theirs": 1} and isinstance(data["lock_ms"], int)
    with pytest.raises(ValueMismatch):
        model.set("frost", 2)


# ---------------------------------------------------------------- small rules
def test_versions_and_credits():
    assert normalize_version("v74") == "74"
    assert normalize_version("e21a9b7df8cc") == "Snapshot e21a9b7"
    assert normalize_version("", (("50", "50.2"), ("51", "51.1")), "51") == "51.1"
    assert normalize_version("", (("50", "50.2"), ("51", "51.1")), "52") == "51.1"
    m = parse_manifest({"id": "x", "name": "X", "origin": "third-party",
                        "authors": ["Jason DeRose (@jderose9)", "Charles Gagnon (@charlesg99)", "X contributors"]}, "t", {})
    assert credit(m) == "By Jason DeRose, Charles Gagnon and contributors"
    assert credit(parse_manifest({"id": "y", "name": "Y", "origin": "third-party"}, "t", {})) == "Community extension"
    assert typeset("Don't") == "Don’t" and typeset("'quoted'") == "'quoted'"


def test_unreadable_generated_file(tmp_path):
    assert bm.load_generated(tmp_path / "missing.json") == {}
    (tmp_path / "bad.json").write_text("[1]")
    assert bm.load_generated(tmp_path / "bad.json") == {}


def _shipped_models(schemas, tmp_path, monkeypatch):
    """(module, its presentation, the model) for every shipped module whose settings are here."""
    from elite_app.registry import load_modules
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    mods, problems = load_modules([MODULES])
    assert mods and not problems
    pres, gen = load_presentation(), bm.load_generated()
    out = []
    for m in mods:
        if m.settings.backend == "gsettings":
            schema = find_schema(m.settings.schema, [schemas])
            if schema is None:
                continue
            store, keys = GSettingsStore(schema, m.settings.hidden, m.settings.groups), set(schema.list_keys())
        else:
            store = open_store(m)
            keys = set(store.keys)
        p = pres.get(m.id, {})
        out.append((m, p, keys, ModuleModel(m, store, p, gen, "50")))
    return out


def test_every_shipped_module_lays_out(schemas, tmp_path, monkeypatch):
    """The real presentation and generated wording against the vendored schemas: no key that isn't
    there, every default and every named value inside its range, every default among its choices."""
    for m, p, keys, model in _shipped_models(schemas, tmp_path, monkeypatch):
        known = keys | set(p.get("adapters", {}))
        assert not [k for k in p.get("rows", {}) if k not in known], m.id
        assert not [k for g in p.get("groups", []) for k in g["keys"] if k not in known], m.id
        for r in model.rows:
            if r["kind"] in ("int", "double"):
                assert r["min"] <= r["default"] <= r["max"], (m.id, r["key"])
                # A control never shows a number other than the one in effect (the design's
                # round 5 check: Dash to Panel's placeholder 0 to 1 ranges).
                assert all(r["min"] <= float(v) <= r["max"] for v in r.get("special") or {}), (m.id, r["key"])
            if r["kind"] == "choice":
                assert r["default"] in [c[0] for c in r["choices"]], (m.id, r["key"])
        assert model.to_qml()["settingCount"] == len(model.rows) > 0
    GLib.MainContext.default().iteration(False)


def test_shipped_rows_name_values_in_words(schemas, tmp_path, monkeypatch):
    """A value that lets the extension or GNOME pick is "Automatic": "Default" means Elite's default
    only, so a caption never reads "Elite default: Default". Choices are named in words, never by
    their raw values ("ContextMenu", "Full_Color", "SuperAlt")."""
    import re
    named_default, raw = [], []
    for m, _p, _keys, model in _shipped_models(schemas, tmp_path, monkeypatch):
        for r in model.rows:
            named_default += [f"{m.id}:{r['key']}" for w in (r.get("special") or {}).values() if re.search("default", w, re.I)]
            for _v, label in r.get("choices") or []:
                if re.fullmatch("default", label, re.I):
                    named_default.append(f"{m.id}:{r['key']}")
                if re.search(r"_|[a-z][A-Z]", label):
                    raw.append(f"{m.id}:{r['key']} {label}")
    assert not named_default and not raw, (named_default, raw)
    GLib.MainContext.default().iteration(False)


def _with_rows(rows: dict) -> dict:
    pres = json.loads(json.dumps(PRES))
    pres["rows"].update(rows)
    return pres


def test_richer_controls_come_through_only_for_rows_that_can_take_them(test_module):
    m, store, _ = test_module
    pres = _with_rows({
        "side": {"control": "pictures", "pictures": {"LEFT": "edge-left", "RIGHT": "edge-right", "UP": "edge-top"}},
        "mode": {"control": "spot", "spots": {"0": [0, 0], "1": [2, 2], "2": [3, 1]}},     # 3 is off the grid
        "count": {"control": "presets", "presets": [3, 5, 5, 8, 99, True, 6.5]},            # repeats, out of range, not whole
        "show-name": {"control": "pictures", "pictures": {"true": "edge-top"}},            # not a choice
        "speed": {"control": "presets", "presets": [0.1, 0.5]},                            # not a whole number
    })
    rows = {r["key"]: r for r in ModuleModel(m, store, pres, GENERATED, "50").rows}
    assert rows["side"]["control"] == "pictures"
    assert rows["side"]["pictures"] == {"LEFT": "edge-left", "RIGHT": "edge-right"}    # only values the key has
    assert rows["mode"]["control"] == "spot" and rows["mode"]["spots"] == {"0": [0, 0], "1": [2, 2]}
    assert rows["count"]["control"] == "presets" and rows["count"]["presets"] == [3, 5, 8]
    assert "control" not in rows["show-name"] and "control" not in rows["speed"]


def test_an_unknown_picture_two_spots_in_one_place_or_one_preset_leave_the_usual_control(test_module):
    m, store, _ = test_module
    pres = _with_rows({
        "side": {"control": "pictures", "pictures": {"LEFT": "a-picture-elite-has-not-got"}},
        "mode": {"control": "spot", "spots": {"0": [1, 1], "1": [1, 1], "2": [0, 0]}},
        "count": {"control": "presets", "presets": [5]},
        "odd": {"control": "sparkles"},
    })
    rows = {r["key"]: r for r in ModuleModel(m, store, pres, GENERATED, "50").rows}
    assert not any("control" in rows[k] for k in ("side", "mode", "count", "odd"))


def test_every_richer_control_in_elites_own_presentation_is_valid():
    pres = load_presentation()
    asked = [(mid, k, r) for mid, p in pres.items() if isinstance(p, dict)
             for k, r in list(p.get("rows", {}).items()) + list(p.get("adapters", {}).items())
             if isinstance(r, dict) and "control" in r]
    assert len(asked) >= 15
    for mid, k, r in asked:
        assert r["control"] in ("pictures", "spot", "presets"), (mid, k)
        if r["control"] == "pictures":
            assert set(r["pictures"].values()) <= bm.SKETCHES, (mid, k)
