"""The window, the main menu, the sidebar's state marks and the Overview, as the GTK app had them, in the real
app in demo mode: Ctrl+Q and Ctrl+W end the app, the main menu's entries, a narrow window's sliding sidebar,
a mark on each module's sidebar row for the state it is in, the Overview's list of your changes, and its
update and takeover cards. The child, window_child.py, says what it saw."""
import json
import subprocess
import sys
import time
from pathlib import Path

from ._child import run_child
from .test_app_boot import _env, _noise, schemas  # noqa: F401 - schemas is a fixture

CHILD = Path(__file__).with_name("window_child.py")


def _command(scenario, log):
    return ["dbus-run-session", "--", "sh", "-c", 'exec "$0" -I "$1" "$2" 2>"$3"',
            sys.executable, str(CHILD), scenario, str(log)]


def _run(schemas, tmp_path, scenario, **extra):  # noqa: F811 - the fixture's value
    return run_child(CHILD, schemas, tmp_path, scenario, **extra)


def _quit_with(schemas, tmp_path, scenario):  # noqa: F811
    """Start the app; it says RESULT just before the key is sent. Then it has 5 s to end by itself."""
    log = tmp_path / "app.log"
    proc = subprocess.Popen(_command(scenario, log), env=_env(schemas, tmp_path), stdout=subprocess.PIPE,
                            text=True)
    try:
        line = proc.stdout.readline()
        while line and not line.startswith("RESULT "):
            line = proc.stdout.readline()
        said = time.monotonic()
        assert line, "the child never said RESULT"
        r = json.loads(line[7:])
        assert r["started"] and r["messages"] == [], r
        try:
            rc = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise AssertionError("the app was still running 5 s after the key") from None
        return rc, time.monotonic() - said, log
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()


def test_ctrl_q_quits_the_app_with_exit_code_0_within_5_seconds(schemas, tmp_path):  # noqa: F811
    rc, took, log = _quit_with(schemas, tmp_path, "quit-q")
    assert rc == 0 and took < 5
    assert _noise(log.read_text()) == []


def test_ctrl_q_quits_while_a_menu_is_open(schemas, tmp_path):  # noqa: F811
    # Qt blocks a window's shortcuts while a popup that Escape closes is open (a menu, a palette, a sheet);
    # Ctrl+Q quits all the same, as in every GNOME app.
    rc, took, log = _quit_with(schemas, tmp_path, "quit-q-menu")
    assert rc == 0 and took < 5
    assert _noise(log.read_text()) == []


def test_ctrl_w_closes_the_window_and_the_app_ends_with_exit_code_0(schemas, tmp_path):  # noqa: F811
    rc, took, log = _quit_with(schemas, tmp_path, "quit-w")
    assert rc == 0 and took < 5
    assert _noise(log.read_text()) == []


def test_the_main_menu_lists_its_entries_and_opens_the_sheets_and_updates(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "menu")
    # Check for updates (clicked in the open menu) opens Updates and the check starts at once.
    assert r["updatePhaseBefore"] != "checking"
    assert r["updatePhase"] == "checking" and r["pageAfterCheck"] == "updates"
    # No takeover, so no "Extensions you already had".
    assert r["entries"] == ["menu-about", "menu-load-setup", "menu-repair", "menu-restore", "menu-same", "menu-save-setup",
                            "menu-shortcuts", "menu-updates"]
    assert r["shortcuts"] == {"overlay": "shortcuts", "marker": True}
    assert r["about"] == {"overlay": "about", "marker": True}


def test_the_main_menu_offers_the_extensions_elite_took_over_only_when_it_took_some(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "menu", ELITE_DEMO_TAKEOVER="1")
    assert r["entries"] == ["menu-about", "menu-load-setup", "menu-repair", "menu-restore", "menu-same", "menu-save-setup",
                            "menu-shortcuts", "menu-takeover", "menu-updates"]


def test_a_setup_saved_from_the_menu_loads_back_through_its_sheet_and_undo_brings_the_change_back(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "setup")
    assert r.get("error") is None, r
    assert any(t.startswith("Your setup is saved as “Elite setup") for t in r["savedToast"]), r["savedToast"]
    sheet = r["sheet"]
    assert sheet["title"] and sheet["lines"] == ["Sets Frost", "Turns off"]
    assert sheet["focus"] == "Cancel"                     # the safe button first
    loaded = r["loaded"]
    assert loaded["frost"] == r["frostBefore"] and loaded["extensionList"] is False and loaded["sheetGone"]
    assert loaded["toasts"] == ["Setup loaded: 1 setting changed, Extension List turned off"]
    # What modules say once they have started goes under it: Undo, pressed next, is still there.
    assert loaded["late"] == ["Setup loaded: 1 setting changed, Extension List turned off\nWheelguard is on.\nEverglass is on."]
    assert r["undone"] == {"frost": 0.9, "extensionList": True}
    # What could be loaded of it can be undone too.
    partly = r["partly"]
    assert partly["toasts"] == ["Not everything could be set. Dash to Panel: The disk is full."]
    assert partly["values"] == [r["frostBefore"], 40] and partly["undone"] == [0.9, 40]
    assert r["messages"] == []


def test_repair_whats_new_and_restore_points_work_with_real_clicks_and_keep_the_focus(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "improvements", ELITE_DEMO_STATES="just-perfection=not-installed", ELITE_DEMO_CLASH="1",
             ELITE_DEMO_INSTALL_S="0")
    assert r["messages"] == []
    assert "Two things need fixing" in r["repairCard"] and r["primaries"] == ["Fix them…"]     # one card, one main button
    assert r["repairOpen"] == {"title": True, "focus": "repairFix"}
    assert r["repaired"] == {"title": True, "focus": "repairClose", "left": 0}
    assert "Two things need fixing" not in r["afterRepair"]
    assert r["whatsNew"] == {"title": True, "focus": "whatsNewDone", "asked": ["fedora-glass"], "back": "whatsNew-fedora-glass"}
    back = r["restore"]
    assert back["none"] and back["focus"] == "restoreDone"
    assert back["asks"] == {"frost": 0.9, "focus": "Cancel"}                  # nothing yet, and the safe button first
    assert back["frost"] == r["frostBefore"]
    assert any(t.startswith("Went back: ") for t in back["toasts"]), back["toasts"]
    assert back["undoSays"] == ["There’s nothing to undo."]       # an Undo that can't says why, and stays to be read
    look = r["restoreLook"]
    assert look["title"] and look["toasts"] == ["Went back"]
    assert look["says"] == ["The only difference is 1 colour or shape of Dash to Panel. Everglass works those out again, to fit "
                            "how your desktop looks now. Module versions stay as they are. You can undo this right after."]


def test_a_window_narrower_than_720_slides_the_sidebar_away_and_a_button_brings_it_back(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "compact")
    assert r["start"]["compact"] is False and r["start"]["shown"] is True
    narrow = r["narrow"]
    assert narrow["compact"] is True and narrow["shown"] is False         # slid out of the window
    assert r.get("error") is None, r["error"]                             # a long note's button, pressed there
    note = r["note"]
    assert note["whole"] and note["pressed"] and note["left"] >= 0 and note["right"] <= 600 and note["bottom"] <= 900, note
    assert r["showButtons"] == 1
    assert r["narrowOpened"]["shown"] is True and r["narrowOpened"]["left"] >= 0
    wide = r["wide"]
    assert wide["compact"] is False and wide["shown"] is True and wide["left"] == r["start"]["left"]
    assert r["showButtonsWide"] == 0                                      # the toolbar button is gone again


def test_the_dash_to_panel_preview_never_draws_its_apps_over_the_tray_at_any_width(schemas, tmp_path):  # noqa: F811
    # A narrow window drew the preview's app icons over its tray icons. Now the apps that don't fit are left
    # out, and in the narrowest previews the tray's own app icons, then its clock, make room for the first app.
    r = _run(schemas, tmp_path, "dtp-preview")
    shown = {}
    for c in r["dtp"]:
        where = f"window {c['width']}, panel {c['size']}"
        apps, (tray_left, tray_right), middle = c["apps"], c["tray"], c["middle"]
        assert apps, where                                                   # the app in front is always there
        assert c["stage"][0] <= c["spawn"][0] and tray_right <= c["stage"][1], where
        assert c["spawn"][1] <= apps[0][0], where
        for a, b in zip(apps, apps[1:], strict=False):
            assert a[1] <= b[0], where                                       # apps never overlap each other
        assert apps[-1][1] <= tray_left, where                               # nor the tray
        # The left-out middle's mark sits between them whenever it has room.
        if middle:
            assert apps[-1][1] <= middle[0][0] and middle[0][1] <= tray_left, where
        shown[c["size"], c["width"]] = (len(apps), c["trayItems"], bool(middle))
    widest = max(w for _s, w in shown)
    assert shown[48, widest] == (7, 8, True)                                 # a wide window shows it all
    assert shown[128, widest][0] < 7 and shown[128, widest][1:] == (8, True)


STATES = ("spawn=error;clipperino=off;wheelguard=needs-relogin;dash-to-panel=not-installed;trayicons=unknown;"
          "deja-window=outdated")


def test_each_module_row_in_the_sidebar_shows_its_states_mark_and_name(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "marks", ELITE_DEMO_STATES=STATES, ELITE_DEMO_UPDATES="1")
    names, rows = r["names"], r["rows"]
    expected = {  # id: (icons, the word "Off", the words in its accessible name)
        "spawn": (["circle-alert"], False, "Needs attention"),
        "clipperino": ([], True, "Off"),
        "wheelguard": (["log-out"], False, "Log out to finish"),
        "dash-to-panel": (["triangle-alert"], False, "Not installed"),
        "trayicons": (["triangle-alert"], False, "Unknown"),
        "deja-window": (["triangle-alert"], False, "Needs an update"),
        "fedora-glass": ([], False, None),
    }
    for mid, (icons, off, words) in expected.items():
        row = rows[mid]
        assert (row["icons"], row["words"] == ["Off"]) == (icons, off), (mid, row)
        if words:
            assert row["accessibleName"] == f"{names[mid]}, {words}", (mid, row)
        else:
            assert row["accessibleName"] == names[mid], (mid, row)
    # Each module's tile is in the module's own colours; off or not installed, it goes grey.
    for mid, tile in r["tiles"].items():
        top, bottom, muted = rows[mid]["tile"]
        off = rows[mid]["words"] == ["Off"] or mid == "dash-to-panel"      # Dash to Panel: not installed
        assert muted is off, (mid, rows[mid]["tile"])
        assert ([top, bottom] == tile) is (not muted), (mid, rows[mid]["tile"], tile)
    # An update is ready: Updates has its dot, and says so by name; nothing else has one.
    assert [eid for eid, row in rows.items() if row["dot"]] == ["updates"]
    assert rows["updates"]["accessibleName"] == "Updates, update ready"


def test_the_updates_row_has_no_dot_when_no_update_is_known(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "marks", ELITE_DEMO_UPDATES="file")
    assert not any(row["dot"] for row in r["rows"].values())
    assert r["rows"]["updates"]["accessibleName"] == "Updates"


def test_the_overview_and_each_module_page_say_the_state_in_words(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "marks", ELITE_DEMO_STATES=STATES)
    # The legend's status lines, in the words StatusLine.qml defines for each state.
    assert set(r["legendWords"]) == {"Needs attention", "Off", "Log out to finish", "Not installed", "Unknown",
                                     "Needs an update"}
    pages, names = r["modulePages"], r["names"]
    assert pages["spawn"] == [f"{names['spawn']} stopped working"]
    assert pages["clipperino"] == [f"{names['clipperino']} is off"]
    assert pages["wheelguard"] == [f"Log out to finish loading {names['wheelguard']}"]
    # A community extension Elite installs from extensions.gnome.org: "yet", and an Install button.
    assert pages["dash-to-panel"] == [f"{names['dash-to-panel']} isn’t installed yet"]
    assert pages["trayicons"] == [f"Elite can’t tell how {names['trayicons']} is doing"]
    assert pages["deja-window"] == [f"{names['deja-window']} needs an update"]
    assert pages["fedora-glass"] == []


def test_the_overviews_changes_list_names_each_changed_setting_until_it_is_reset(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "changes")
    lock, look_ahead = r["wanted"]
    assert r["setErrors"] == ["", ""] and r["resetError"] == ""
    assert r["before"] == []
    assert sorted(r["listed"]) == sorted([lock, look_ahead])
    assert r["afterReset"] == [look_ahead]
    assert r["values"]["pre_ms"] == 90 and r["values"]["lock_ms"] != 450
    # Everglass was called Fedora Glass before: a search for that still finds it.
    assert r["oldName"]


def test_the_overview_offers_the_ready_update_and_its_button_opens_updates(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "update-card", ELITE_DEMO_UPDATES="1")
    # Module updates: each module is a package of its own, so the card names what is new.
    assert r["cards"] == ["Updates are ready to install"]
    assert "missing" not in r
    assert r["pageBefore"] == "overview" and r["pageAfter"] == "updates"


def test_the_takeover_card_hides_and_is_marked_seen_when_dismissed(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "takeover-dismiss", ELITE_DEMO_TAKEOVER="1")
    assert any(t.startswith("Elite took over") for t in r["cards"])
    assert r["seenBefore"] is False and r["seenAfter"] is True
    assert not any(t.startswith("Elite took over") for t in r["cardsAfter"])
    assert r["overlay"] == ""                       # dismissed, not opened


def test_the_takeover_cards_review_button_opens_the_takeover_sheet(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "takeover-review", ELITE_DEMO_TAKEOVER="1")
    assert "missing" not in r
    assert r["overlay"] == "takeover" and r["sheetText"] is True


def test_a_setup_that_adds_commands_says_so_first_to_eyes_and_screen_readers(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "setup-commands")
    c = r["commands"]
    line = "“Files” runs sh -c 'touch /tmp/x <b>this</b>' <!-- and this"        # as it is, never as markup
    assert c["warningShown"] and c["focus"] == "setupCommandsWarning" and line in c["focusName"]
    assert line in c["description"] and "The file is " in c["description"]
    # Every one of them, in a list that opens at its top and scrolls.
    assert all(f"“True” runs true {n}" in c["focusName"] for n in range(45)) and r["scrolls"] == [0, True]
    # And what the file can't set here: Everglass is on, and works out this computer's own.
    assert c["stays"] == ["Each module in the setup ends up as it was on the computer it came from. Everglass works out its "
                          "colours and shapes for Dash to Panel and Spawn on this computer itself. You can undo this right after."]
    assert c["button"] == ["Load, with commands", "secondary"]
    assert r["messages"] == []
