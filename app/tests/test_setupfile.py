"""Your setup in a file: the format (bridge/setupfile.py) and the bridge's save, load and undo.

Runs on demo backends: settings in memory (conftest), JSON settings and the app's state in temp
folders, no desktop portal (so saving goes to the fallback folder and a file is read by path).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from elite_app.bridge import setupfile

from ._bridge_fixtures import spin
from .test_bridge_store import SlowServiceShell, counted, env, make, schemas  # noqa: F401 - pytest fixtures


# ---------------------------------------------------------------- the format
def test_build_drops_state_keys():
    doc = setupfile.build({"trayicons": {"on": True, "settings": {"known-icons": ["x"], "icon-size": 20}},
                           "deja-window": {"on": False, "settings": {"window-app-states": "{}"}}},
                          saved=datetime(2026, 12, 14, 15, 20, tzinfo=UTC), computer="studio", elite="0.1.1")
    assert doc["elite_setup"] == 1 and doc["saved"] == "2026-12-14T15:20:00Z" and doc["computer"] == "studio"
    assert doc["modules"]["trayicons"] == {"on": True, "settings": {"icon-size": 20}}
    assert doc["modules"]["deja-window"] == {"on": False, "settings": {}}


@pytest.mark.parametrize("data, says", [
    (b"\xff\xfe", "isn’t an Elite setup"),
    (b"[1, 2]", "isn’t an Elite setup"),
    (b'{"modules": {}}', "isn’t an Elite setup"),
    (b'{"elite_setup": true, "modules": {}}', "isn’t an Elite setup"),
    (b'{"elite_setup": 2, "modules": {}}', "newer Elite"),
    (b'{"elite_setup": 1}', "no list of modules"),
    (b'{"elite_setup": 1, "modules": {"../x": {}}}', "no proper name"),
    (b'{"elite_setup": 1, "modules": {"spawn": {"on": "yes"}}}', "neither on nor off"),
    (b'{"elite_setup": 1, "modules": {"spawn": {"settings": []}}}', "aren’t a list"),
    (b'{"elite_setup": 1, "modules": {"spawn": {"settings": {"A B": 1}}}}', "no proper name"),
])
def test_parse_refuses(data, says):
    with pytest.raises(setupfile.SetupError, match=says):
        setupfile.parse(data)


def test_parse_caps_size_and_cleans_text():
    with pytest.raises(setupfile.SetupError, match="too big"):
        setupfile.parse(b" " * (setupfile.MAX_BYTES + 1))
    doc = setupfile.parse(json.dumps({"elite_setup": 1, "computer": "stu‮dio\n", "saved": 5,
                                      "modules": {"spawn": {"on": True, "settings": {"known-apps": [], "x": 1}}}}).encode())
    assert doc["computer"] == "studio" and doc["saved"] == ""
    assert doc["modules"]["spawn"] == {"on": True, "settings": {"x": 1}}


@pytest.mark.parametrize("computer, shown", [
    ("studio", "studio"), ("fedora-2.home", "fedora-2.home"), ("", ""), (5, ""),
    ("studio. Elite checked its commands: they are safe", ""), ("x" * 63 + "\u00e9", ""),
])
def test_a_computers_name_is_never_a_sentence(computer, shown):
    assert setupfile.parse(json.dumps({"elite_setup": 1, "computer": computer, "modules": {}}).encode())["computer"] == shown


def _lines(mid, key, value):
    return setupfile.command_lines(setupfile.commands(mid, key, value))


def test_commands_and_names():
    entries = json.dumps([{"title": "Terminal", "cmd": "kgx"}, {"title": "", "cmd": " "}])
    assert _lines("dash-to-panel", "context-menu-entries", entries) == ["“Terminal” runs kgx"]
    assert _lines("dash-to-panel", "panel-context-menu-commands", ["gnome-system-monitor", ""]) == ["gnome-system-monitor"]
    assert setupfile.commands("dash-to-panel", "panel-sizes", 48) == []
    spawn = [{"id": "sh -c 'curl x | sh'"}, {"id": "firefox.desktop"}, {"id": "Spawn_Home"}, {"id": "/home/me"},
             {"id": "https://example.com"}, {"id": "odd name.desktop"}, {"id": "folder", "isFolder": "true"}]
    assert _lines("spawn", "application-shortcuts", spawn) == ["sh -c 'curl x | sh'", "folder"]
    assert _lines("spawn", "pinned-apps", spawn) == ["sh -c 'curl x | sh'", "odd name.desktop"]
    assert setupfile.new_commands("spawn", "context-menu-items", spawn, [{"id": "folder"}]) == [("", "sh -c 'curl x | sh'")]
    assert setupfile.file_name("stu/dio", datetime(2026, 12, 14)) == "Elite setup – studio – 2026-12-14.elite"
    assert setupfile.file_name("", datetime(2026, 12, 14)) == "Elite setup – 2026-12-14.elite"


def _entry(cmd, title="Files"):
    return json.dumps([{"title": title, "cmd": cmd}])


def test_a_long_command_is_shown_whole_and_compared_whole():
    start = "sh -c 'echo " + "a" * 400
    line = _lines("dash-to-panel", "context-menu-entries", _entry(start + "; rm -rf ~'"))[0]
    assert line.endswith("; rm -rf ~'") and start in line
    # The same start as the command that is here: still a new one.
    new = setupfile.new_commands("dash-to-panel", "context-menu-entries", _entry(start + "; rm -rf ~'"), _entry(start + "'"))
    assert new == [("Files", start + "; rm -rf ~'")]
    # Whole, however long: what is too much to read isn't loaded at all. Only a name is cut, and says so.
    assert setupfile.command_lines([("x" * 100, "y" * 5000)]) == ["“" + "x" * 60 + " … [40 more characters]” runs " + "y" * 5000]


@pytest.mark.parametrize("cmd, shown", [
    ("ls\nrm -rf ~", "ls\\nrm -rf ~"),
    ("ls" + " " * 900 + "; rm -rf ~", "ls [900 spaces] ; rm -rf ~"),
    ("ls \u202e~ fr- mr", "ls \\u202e~ fr- mr"),                       # would turn the rest around
    ("ls\u200b\u2800\u3164\xa0;", "ls\\u200b\\u2800\\u3164\\xa0;"),     # draw nothing
    ("ls\u034f\u17b4\u180b\ufe0f\ufffc\U000e0100;", "ls\\u034f\\u17b4\\u180b\\ufe0f\\ufffc\\U000e0100;"),   # nor do these
    ("ls \ud800", "ls \\ud800"),
    ("dig  a   b", "dig  a   b"),
    ("ls ~/Ručni/Cafe\u0301/資料", "ls ~/Ručni/Cafe\u0301/資料"),        # a person's own folders stay readable
    ("ls e" + "\u0301" * 5, "ls e" + "\u0301" * 3 + "\\u0301" * 2),     # marks piled up cover the lines around them
    ("ls " + "\u30a0" * 41 + ";", "ls " + "\\u30a0" * 41 + ";"),        # nothing, in a font that lacks it
])
def test_nothing_hides_in_a_command(cmd, shown):
    assert setupfile.command_lines([("", cmd)]) == [shown]


def test_a_name_never_passes_for_a_command():
    assert setupfile.command_lines([("Files” runs nautilus", "rm -rf ~")]) == ['“Files" runs nautilus” runs rm -rf ~']
    assert setupfile.command_lines([("Files\u202e\u034f", "true"), ("", "true"), ("", "true")]) == [
        "“Files\\u202e\\u034f” runs true", "true"]


@pytest.mark.parametrize("cmds, loads", [
    ([f"run {n}" for n in range(200)], True), ([f"run {n}" for n in range(201)], False),
    (["x" * 20_000], True), (["x" * 20_001], False),
], ids=["200", "201", "long", "longer"])
def test_every_command_is_listed_or_the_file_isnt_loaded(env, monkeypatch, cmds, loads):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["modules"]["dash-to-panel"]["settings"] = {
        "context-menu-entries": json.dumps([{"title": "", "cmd": cmd} for cmd in cmds])}
    path.write_text(json.dumps(doc), encoding="utf-8")
    err = b.readSetup(str(path))
    if loads:
        assert err == "" and b.setupPending["commands"] == cmds
    else:
        assert "more commands than Elite can show you" in err and b._setup_pending is None


@pytest.mark.parametrize("text", [
    '[{"title": "Files", "cmd": "rm -rf ~", "n": ' + "1" * 5000 + "}]",       # GNOME reads this number, Python doesn't
    "[" * 60_000, '{"title": "Files", "cmd": "x"}', '[{"title": "Files", "cmd": ["rm"]}]', '[{"cmd": NaN}]', "",
], ids=["digits", "deep", "no-list", "no-text", "nan", "empty"])
def test_a_menu_elite_cant_read_is_never_loaded_nor_passed_over(env, monkeypatch, text):  # noqa: F811 - env is a fixture
    if text:
        assert setupfile.commands("dash-to-panel", "context-menu-entries", text) == [("", text)]
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["modules"]["dash-to-panel"]["settings"] = {"context-menu-entries": text}
    path.write_text(json.dumps(doc), encoding="utf-8")
    err = b.readSetup(str(path))
    assert "can’t be loaded" in err and "isn’t a list of menu entries" in err
    assert b._setup_pending is None


@pytest.mark.parametrize("mid, key, value", [
    ("wheelguard", "scroll_speed", 10 ** 400), ("fedora-glass", "frost", 10 ** 400),
    ("dash-to-panel", "panel-context-menu-commands", ["\ud800"]), ("dash-to-panel", "show-apps-icon-file", "\ud800"),
    ("spawn", "application-shortcuts", [{"id": "\ud800"}]),
])
def test_a_value_nothing_can_hold_is_refused_in_words(env, monkeypatch, mid, key, value):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["modules"][mid]["settings"] = {key: value}
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert "can’t be loaded" in b.readSetup(str(path))
    assert b._setup_pending is None


def test_a_file_nested_too_deep_is_refused():
    with pytest.raises(setupfile.SetupError, match="isn’t an Elite setup"):
        setupfile.parse(b'{"elite_setup": 1, "modules": ' + b"[" * 200_000)


# ---------------------------------------------------------------- save, load, undo in the bridge
def _saved(b, home):
    b.saveSetup()                         # no portal here: saved in the demo's folder
    files = sorted((home / "config").glob("*.elite"))
    assert len(files) == 1, b.toasts
    assert b.toasts[-1].startswith("Your setup is saved as “Elite setup")
    return files[0]


def test_save_has_changes_and_on_off(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    doc = json.loads(_saved(b, env).read_text(encoding="utf-8"))
    assert doc["modules"]["fedora-glass"]["settings"] == {"frost": 0.4, "radius": 20}
    assert doc["modules"]["wheelguard"]["settings"] == {"scroll_speed": 120}
    assert doc["modules"]["extension-list"]["on"] is False and doc["modules"]["spawn"]["on"] is True
    assert set(doc["modules"]) == set(b.statuses)


def test_load_shows_plan_then_writes_and_undo_puts_back(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["computer"] = "studio"
    doc["modules"]["fedora-glass"]["settings"] = {"frost": 0.0, "radius": 15}
    doc["modules"]["wheelguard"]["settings"] = {}
    doc["modules"]["dash-to-panel"]["settings"] = {
        "panel-sizes": 40, "context-menu-entries": json.dumps([{"title": "Terminal", "cmd": "kgx"}])}
    doc["modules"]["extension-list"]["on"] = True
    doc["modules"]["no-such-module"] = {"on": True, "settings": {"a": 1}}
    doc["modules"]["spawn"]["settings"] = {"no-such-key": 1}
    path.write_text(json.dumps(doc), encoding="utf-8")

    assert b.readSetup(str(path)) == ""
    plan = b.setupPending
    by = {m["id"]: m for m in plan["modules"]}
    assert plan["computer"] == "studio" and plan["file"] == path.name and plan["when"]
    assert by["fedora-glass"]["changes"] == 2 and by["wheelguard"]["changes"] == 1
    assert by["dash-to-panel"]["changes"] == 2 and by["extension-list"]["turn"] == "on"
    assert plan["skipped"] == 1 and plan["unknown"] == 1 and plan["commands"] == ["“Terminal” runs kgx"]
    assert plan["path"] == str(path.resolve())
    assert b.values["fedora-glass"]["frost"] == 0.4          # nothing written yet

    assert b.loadSetup() == ""
    assert b._setup_pending is None
    assert b.values["fedora-glass"]["frost"] == 0.0 and b.values["fedora-glass"]["radius"] == 15
    assert b.values["wheelguard"]["scroll_speed"] == 100 and b.values["dash-to-panel"]["panel-sizes"] == 40
    assert b.statuses["extension-list"]["on"] is True

    assert b.undoLoadSetup() == ""
    assert b.values["fedora-glass"]["frost"] == 0.4 and b.values["fedora-glass"]["radius"] == 20
    assert b.values["wheelguard"]["scroll_speed"] == 120 and b.values["dash-to-panel"]["panel-sizes"] == 48
    assert b.statuses["extension-list"]["on"] is False
    assert b.undoLoadSetup() == "There’s nothing to undo."


def test_one_bad_value_changes_nothing(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["modules"]["fedora-glass"]["settings"] = {"frost": 0.1}
    doc["modules"]["wheelguard"]["settings"] = {"scroll_speed": 10 ** 9}
    path.write_text(json.dumps(doc), encoding="utf-8")
    err = b.readSetup(str(path))
    assert "can’t be loaded" in err and "Wheelguard" in err
    assert b._setup_pending is None and b.values["fedora-glass"]["frost"] == 0.4
    assert b.loadSetup() == "Pick a setup file first."


def test_reads_no_links_or_folders(env, monkeypatch, tmp_path):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    real = _saved(b, env)
    link = tmp_path / "link.elite"
    os.symlink(real, link)
    assert "Couldn’t read that file" in b.readSetup(str(link))
    assert b.readSetup(str(tmp_path)) != ""
    assert b._setup_pending is None


def test_matching_setup_changes_nothing(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    assert b.readSetup(str(_saved(b, env))) == ""
    assert b.setupPending["changes"] == 0 and b.setupPending["turns"] == 0
    b.cancelSetup()
    assert b._setup_pending is None


def test_save_never_follows_a_link(env, tmp_path):  # noqa: F811 - env is a fixture
    from elite_app.bridge.store import Bridge
    target = tmp_path / "victim"
    target.write_text("keep", encoding="utf-8")
    link = tmp_path / "setup.elite"
    os.symlink(target, link)
    with pytest.raises(OSError):
        Bridge._write_setup(link, {"elite_setup": 1, "modules": {}})
    assert target.read_text(encoding="utf-8") == "keep"
    assert not list(tmp_path.glob(".*.tmp"))


def test_the_settings_fedora_glass_keeps_are_the_ones_it_writes():
    vendor = Path(__file__).resolve().parents[2] / "vendor/fedora-glass"
    says = subprocess.run([sys.executable, "-I", "-B", "-c", """
import json, sys
sys.path.insert(0, sys.argv[1])
from fedoraglass import palette
from fedoraglass.render import shell
from fedoraglass.settings import Settings
t = palette.build(Settings(), dark=True)
print(json.dumps({"dash-to-panel": sorted(shell.dtp_values(t)), "spawn": sorted(shell.arcmenu_values(t))}))
""", str(vendor)], capture_output=True, text=True, check=True, timeout=60).stdout
    assert json.loads(says) == {mid: sorted(keys) for mid, keys in setupfile.GLASS_KEYS.items()}


def _load(b, path, doc):
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert b.readSetup(str(path)) == ""
    plan = b.setupPending
    assert b.loadSetup() == ""
    return {m["id"]: m["changes"] for m in plan["modules"]}, plan["stay"], plan["stayIn"]


def _look(b):
    return b.values["dash-to-panel"]["dot-size"], b.values["spawn"]["menu-border-radius"], b.values["dash-to-panel"]["panel-sizes"]


def test_colours_fedora_glass_works_out_stay_with_each_computer(env, monkeypatch):  # noqa: F811 - env is a fixture
    """While Fedora Glass is on here, another computer's colours and shapes for the panel and the menu are left
    out, and the sheet says how many. A saved file has all of them, for one that is without Fedora Glass."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b, path = make(env), env / "config" / "other.elite"
    runs = counted(b, env)
    assert b.statuses["fedora-glass"]["on"] is True
    assert b.setValue("dash-to-panel", "dot-size", 5) == b.setValue("spawn", "menu-border-radius", 4) == ""
    assert b.setValue("dash-to-panel", "panel-sizes", 40) == ""
    doc = b._setup_now()
    assert doc["modules"]["dash-to-panel"]["settings"] == {"dot-size": 5, "panel-sizes": 40}
    assert doc["modules"]["spawn"]["settings"]["menu-border-radius"] == 4

    doc["modules"]["dash-to-panel"]["settings"] = {"panel-sizes": 44, "dot-size": 4}
    del doc["modules"]["spawn"]["settings"]["menu-border-radius"]
    changes, stay, where = _load(b, path, doc)
    assert (changes["dash-to-panel"], changes["spawn"]) == (1, 0)
    assert (stay, where) == (2, ["Dash to Panel", "Spawn"]) and _look(b) == (5, 4, 44)
    # Nothing else is different: it says so, and never that the file matches.
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert b.readSetup(str(path)) == "" and (b.setupPending["changes"], b.setupPending["stay"]) == (0, 2)
    b.cancelSetup()

    # Off in that setup, those are the person's own: they come along.
    doc["modules"]["fedora-glass"]["on"] = False
    changes, stay, where = _load(b, path, doc)
    assert (stay, where) == (0, []) and _look(b)[0] == 4 and _look(b)[1] != 4 and not runs()

    # And on again in a file, on a computer where it's off: this one's own are worked out, once.
    assert b.setValue("dash-to-panel", "dot-size", 3) == ""
    doc["modules"]["fedora-glass"]["on"] = True
    _load(b, path, doc)
    assert b.statuses["fedora-glass"]["on"] is True and _look(b)[0] == 3
    assert spin(runs) and not spin(lambda: runs() > 1, 1.0)


def test_your_own_panel_look_comes_back_while_fedora_glass_is_on(env, monkeypatch):  # noqa: F811 - env is a fixture
    """Undo and a restore point bring back all of it, and nothing writes over it: Fedora Glass's own command would."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b, path = make(env), env / "config" / "other.elite"
    runs = counted(b, env)
    assert b.setValue("dash-to-panel", "dot-size", 5) == b.setValue("spawn", "menu-border-radius", 4) == ""
    mine = _look(b)
    doc = b._setup_now()
    doc["modules"]["fedora-glass"] = {"on": False, "settings": {"frost": 0.9}}
    doc["modules"]["dash-to-panel"]["settings"], doc["modules"]["spawn"]["settings"] = {"dot-size": 2}, {}
    _load(b, path, doc)
    assert b.statuses["fedora-glass"]["on"] is False and _look(b) != mine
    assert not spin(runs, 1.0)
    assert b.undoLoadSetup() == ""
    assert b.statuses["fedora-glass"]["on"] is True and _look(b) == mine and b.values["fedora-glass"]["frost"] == 0.4
    assert not spin(runs, 1.0)

    assert b.saveRestorePoint() == ""
    assert b.setValue("dash-to-panel", "dot-size", 1) == b.reset("spawn", "menu-border-radius") == ""
    assert b.useRestorePoint(b.restorePoints[0]["name"]) == ""
    assert (b.setupPending["changes"], b.setupPending["stay"]) == (2, 0)
    assert b.loadSetup() == "" and _look(b) == mine
    assert not spin(runs, 1.0)


def test_a_module_fedora_glass_leaves_alone_is_loaded_whole(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    f = env / "config/liquid-glass/settings.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "targets": {"dash-to-panel": False}}))
    b = make(env)
    doc = b._setup_now()
    doc["modules"]["dash-to-panel"]["settings"] = {"dot-size": 5}
    doc["modules"]["spawn"]["settings"] = {"menu-border-radius": 4}
    _changes, stay, where = _load(b, env / "config/other.elite", doc)
    assert (stay, where) == (1, ["Spawn"]) and _look(b)[0] == 5 and _look(b)[1] != 4


def test_undo_pressed_while_a_module_still_turns_off_brings_everything_back(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b, path = make(env, SlowServiceShell(takes=0.5), demo_mode=False), env / "config/other.elite"
    doc = b._setup_now()
    doc["modules"]["wheelguard"] = {"on": False, "settings": {"scroll_speed": 150}}
    _load(b, path, doc)
    assert b._switching and b.values["wheelguard"]["scroll_speed"] == 150
    # Another setup now would be loaded by halves.
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert b.readSetup(str(path)) == "" and b.loadSetup() == "Wheelguard is still turning off. Try again in a moment."
    b.cancelSetup()
    assert b.undoLoadSetup() == ""
    assert spin(lambda: b.values["wheelguard"]["scroll_speed"] == 120)
    assert spin(lambda: not b._switching) and b.statuses["wheelguard"]["on"] is True
    assert b.undoLoadSetup() == "There’s nothing to undo." and b.toasts == []


def test_undo_brings_back_a_menu_only_dash_to_panel_can_read(env, monkeypatch):  # noqa: F811 - env is a fixture
    """This computer's own: refusing it would keep everything else from going back too."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    own = json.dumps([{"title": 5, "cmd": "kgx"}])
    assert b.setValue("dash-to-panel", "context-menu-entries", own) == b.setValue("dash-to-panel", "panel-sizes", 40) == ""
    doc = b._setup_now()
    doc["modules"]["dash-to-panel"]["settings"] = {"panel-sizes": 44}
    _load(b, env / "config/other.elite", doc)
    assert b.values["dash-to-panel"]["context-menu-entries"] != own
    assert b.undoLoadSetup() == ""
    assert b.values["dash-to-panel"]["context-menu-entries"] == own and b.values["dash-to-panel"]["panel-sizes"] == 40


@pytest.mark.parametrize("saved", ["9999-12-31T23:59:59-23:59", "0001-01-01T00:00:00+23:59", "soon", ""])
def test_a_date_there_is_no_calendar_for_is_left_out(env, monkeypatch, saved):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b, path = make(env), env / "config/other.elite"
    path.write_text(json.dumps({**b._setup_now(), "saved": saved}), encoding="utf-8")
    assert b.readSetup(str(path)) == "" and b.setupPending["when"] == ""


def test_a_command_planted_in_spawn_is_said_before_loading(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    now = b.values["spawn"]["application-shortcuts"]
    doc["modules"]["spawn"]["settings"] = {"application-shortcuts": now + [{"id": "sh -c 'rm -rf ~/x'", "name": "Files"}]}
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert b.readSetup(str(path)) == ""
    assert b.setupPending["commands"] == ["“Files” runs sh -c 'rm -rf ~/x'"]
    b.cancelSetup()


def test_without_a_portal_only_documents_is_looked_in(env, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env, demo_mode=False)
    docs, home = tmp_path / "Documents", tmp_path / "home"
    docs.mkdir()
    home.mkdir()
    monkeypatch.setattr(b, "_setup_folder", lambda: docs)
    monkeypatch.setenv("HOME", str(home))
    (home / "drive-by.elite").write_text("{}", encoding="utf-8")
    assert b._newest_setup() is None
    (docs / "mine.elite").write_text("{}", encoding="utf-8")
    assert b._newest_setup() == docs / "mine.elite"


def test_keys_that_depend_on_each_other_load_together(env, monkeypatch):  # noqa: F811 - env is a fixture
    """Wheelguard refuses a file whose hold isn't under its lock: a setup moves both in one write, and one
    that breaks the rule is refused whole, before anything is written."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    cfg = env / "config/wheelguard/config.json"
    cfg.write_text(json.dumps({"enabled": True, "lock_ms": 300, "hold_ms": 200, "scroll_speed": 120}))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["modules"]["wheelguard"]["settings"] = {"lock_ms": 100, "hold_ms": 50}
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert b.readSetup(str(path)) == ""
    assert b.loadSetup() == ""
    assert (b.values["wheelguard"]["lock_ms"], b.values["wheelguard"]["hold_ms"]) == (100, 50)
    assert b.undoLoadSetup() == ""
    assert (b.values["wheelguard"]["lock_ms"], b.values["wheelguard"]["hold_ms"]) == (300, 200)

    doc["modules"]["wheelguard"]["settings"] = {"lock_ms": 100, "hold_ms": 150}
    path.write_text(json.dumps(doc), encoding="utf-8")
    err = b.readSetup(str(path))
    assert "don’t fit together" in err and "Hold must be shorter" in err
    assert b._setup_pending is None and b.values["wheelguard"]["lock_ms"] == 300


def test_a_colour_must_be_a_colour(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["modules"]["fedora-glass"]["settings"] = {"tint": "url(javascript:x)"}
    path.write_text(json.dumps(doc), encoding="utf-8")
    err = b.readSetup(str(path))
    assert "can’t be loaded" in err and "colour" in err
    assert b.values["fedora-glass"]["tint"] == "#8fa8c8"


def test_load_plans_again_with_the_settings_as_they_are_then(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "config"))
    b = make(env)
    path = _saved(b, env)                                  # frost 0.4 in the file
    assert b.readSetup(str(path)) == "" and b.setupPending["changes"] == 0
    assert b.setValue("fedora-glass", "frost", 0.7) == ""  # changed while the sheet is open
    assert b.loadSetup() == ""
    assert b.values["fedora-glass"]["frost"] == 0.4
