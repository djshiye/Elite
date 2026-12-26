"""The Updates page, the takeover sheet, a module page's cards and search, in the real app in demo mode with
real key and mouse input: Check again and what the page says while checking, installing, or with no updater;
the takeover sheet and its Done button; the own-copy card and Use Elite's copy; the card for settings that
can't be read; and searching by a key, a section title and a module name. The child, pages_child.py, says
what it saw."""
from pathlib import Path

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("pages_child.py")


def _run(schemas, tmp_path, scenario, **extra):  # noqa: F811 - the fixture's value
    return run_child(CHILD, schemas, tmp_path, scenario, **extra)


def test_check_again_is_offered_when_a_check_can_run_and_starts_one(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "updates-unknown")
    assert r["settled"]["checkAgain"] is True and r["settled"]["phase"] == "idle"
    # Pressing it with the mouse starts a check, and while it runs the button is gone and the page says so.
    assert r["during"]["phase"] == "checking" and r["during"]["checkAgain"] is False
    assert "Checking for updates…" in r["during"]["texts"]
    assert "Asking your package manager. This takes a few seconds." in r["during"]["texts"]
    assert r["after"]["phase"] == "idle" and r["after"]["checkAgain"] is True


def test_the_page_lists_every_module_with_the_version_elite_brings(schemas, tmp_path):  # noqa: F811
    # The page lists the seven modules and their versions once; each one updates by itself.
    r = _run(schemas, tmp_path, "updates-unknown")
    assert len(r["modules"]) == 7
    for name, version in r["modules"]:
        assert name in r["settled"]["texts"] and version in r["settled"]["texts"], (name, version)


def test_a_check_that_cant_tell_shows_the_reports_own_message(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "updates-unknown")
    assert "Elite couldn’t check for updates" in r["settled"]["texts"]
    assert "The package service did not answer in time." in r["settled"]["texts"]


def test_with_no_updater_the_page_says_updates_come_with_the_package_and_offers_no_check(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "updates-none")
    v = r["noUpdater"]
    assert v["available"] is False and v["checkAgain"] is False and v["phase"] == "idle"
    assert "Elite updates with your system" in v["texts"]
    assert any(t.startswith("Updates come with Elite’s package, through your system’s software updates.")
               for t in v["texts"]), v["texts"]


def test_while_installing_the_page_says_so_in_words_and_offers_no_check(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "updates-install")
    assert r["ready"]["checkAgain"] is False and "Updates are ready" in r["ready"]["texts"]
    assert "Clipperino 2.1.0 and Spawn 1.9.0 are available." in r["ready"]["texts"]
    v = r["installing"]
    assert v["phase"] == "installing" and v["checkAgain"] is False
    assert "Installing updates…" in v["texts"]
    assert "Don’t log out until this finishes. Your settings stay as they are." in v["texts"]


def test_the_takeover_sheet_with_nothing_taken_over_says_so(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "takeover-empty")
    assert "Elite hasn’t taken over any of your extensions." in r["sheet"]
    assert r["hasDone"] is True and r["overlayAfter"] == ""


def test_done_closes_the_takeover_sheet_and_marks_the_entries_seen(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "takeover-done", ELITE_DEMO_TAKEOVER="1")
    assert r["seenBefore"] is False
    assert "Extensions you already had" in r["sheet"]
    assert "Elite hasn’t taken over any of your extensions." not in r["sheet"]
    assert r["hasDone"] is True
    assert r["overlayAfter"] == "" and r["seenAfter"] is True
    assert "Extensions you already had" not in r["sheetAfter"]


def test_a_module_on_the_persons_own_copy_offers_elites_copy_and_says_so_when_pressed(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "own-copy", ELITE_DEMO_OWN_COPY="wheelguard")
    card = r["cards"]["ownCopyCard"]
    assert card["title"] == f"You’re using your own copy of {r['name']}"
    assert r["useShown"] is True
    assert f"{r['name']} uses Elite’s copy from your next login" in r["toasts"]


def test_a_module_whose_settings_cant_be_read_shows_the_reason_and_no_reset(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "unavailable")
    card = r["cards"]["unavailableCard"]
    assert card["title"] == f"{r['name']}’s settings aren’t available"
    assert card["body"] == "The settings file is not readable."
    assert r["resetOffered"] is False


def test_a_community_extension_that_isnt_installed_installs_from_its_page_and_its_settings_follow(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "install", ELITE_DEMO_STATES="clipperino=not-installed",
             ELITE_DEMO_COMMUNITY="clipperino", ELITE_DEMO_INSTALL_S="0.6")
    card = r["cards"]["notInstalledCard"]
    assert card["title"] == f"{r['name']} isn’t installed yet"
    assert "extensions.gnome.org" in card["body"] and r["rowsBefore"] == 0
    assert r["installShown"] is True and r["installing"] is True
    assert f"{r['name']} is installed from extensions.gnome.org." in r["toasts"]
    # Installed and on, its card gone, and its settings there without a restart.
    assert r["statusAfter"] == "on" and r["cardAfter"] is False and r["rowsAfter"] > 5


def test_search_finds_a_setting_by_its_key_a_section_title_and_a_module_name(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "search")
    f, s = r["facts"], r["search"]
    assert f["showIndicator"] == "Pause switch in Quick Settings"
    # By key: the field holds what was typed, the page counts the hits, and the first one in view is Everbar's.
    assert s["key"]["field"] == ["show-in-quick-settings"], s["key"]
    assert s["key"]["subtitle"].startswith("1 setting for “show-in-quick-settings”"), s["key"]
    assert s["key"]["first"] == f["showIndicator"] and s["key"]["firstKey"] == "window-memory.show-in-quick-settings"
    # By a section title: every hit is in that section's module, and the first is one of the section's settings.
    sec = s["section"]
    assert sec["subtitle"].endswith(f"for “{r['sectionTitle']}”"), sec
    assert sec["first"] in f["sections"][r["sectionTitle"]], sec
    # By a module name: the module itself, once, and not each of its settings.
    mod = s["module"]
    assert mod["modules"] == ["wheelguard"] and mod["subtitle"].startswith("1 module"), mod
    assert mod["subtitle"].endswith(f"for “{f['wheelguardName']}”") and mod["total"] < 3, mod
    # A word in a module's name and in some of its settings: the module, then those settings (once all 210 rows),
    # the ones that say it in their own title first.
    panel = s["panel"]
    assert panel["modules"] == ["everbar"] and panel["total"] < 90, panel
    assert "panel" in panel["first"].lower() and "panel" in panel["titles"][1].lower(), panel
    # Nonsense finds nothing and says so.
    nope = s["nothing"]
    assert nope["first"] is None and nope["subtitle"] in ("", None)
    assert "Nothing matches “qzxjvkw”" in nope["texts"]
    # Either spelling finds the same settings (review round 10).
    assert s["american"]["first"] is not None and s["american"]["count"].endswith("found")
    assert s["british"]["count"] == s["american"]["count"] and s["british"]["first"] == s["american"]["first"]


def test_all_settings_filters_by_key_and_by_section_and_says_when_nothing_matches(schemas, tmp_path):  # noqa: F811
    f = _run(schemas, tmp_path, "all-filter")["filter"]
    # A setting's own key, as dconf and bug reports name it.
    assert f["key"]["keys"] == ["trans-bg-color"] and f["key"]["count"].startswith("1 ")
    # A word only the section's title has: every setting in Grouping, and only those.
    assert f["section"]["count"].startswith("8 ") and len(f["section"]["keys"]) == 8
    assert all(k.startswith("group-apps-") for k in f["section"]["keys"])
    assert f["nothing"]["keys"] == []
    assert sorted(f["nothing"]["empty"]) == ["No settings match “qzxjvkw”", "Try another word, or clear the filter."]
    # Either spelling (review round 10: "colour" found nothing, "color" found 46).
    assert f["american"]["keys"] and f["british"]["keys"] == f["american"]["keys"], f
    assert f["british"]["count"] == f["american"]["count"]
    assert f["grey"]["keys"] == f["gray"]["keys"], f


def test_text_fields_tell_a_screen_reader_their_place_and_hints_on_every_qt(schemas, tmp_path):  # noqa: F811
    # Qt 6.10 swaps a text field's Accessible.description for its placeholderText whenever the field is made
    # with accessibility on and each time accessibility turns on (review round 9): a search hit's text field
    # lost "1 of 1", the color code field "Enter applies it", a number field "Elite default". Elite's fields
    # carry their description on placeholderText, which Qt keeps on every version.
    d = _run(schemas, tmp_path, "described")["described"]
    assert set(d) == {"turned on", "changed", "made while on", "on again"}, d
    for label, got in d.items():
        assert got["active"] is True, (label, got)
        for name in ("field", "number"):
            said, meant = got[name]
            assert meant and said == meant, (label, name, got)
        said, note, text = got["row"]
        assert note and text and said == note, (label, got)      # the search hit's place, "1 of 1"
    assert d["changed"]["field"][1] == "Use a color code like #3584e4"
    assert d["changed"]["number"][1] != "Elite default: 10 ms"    # a typed error replaces it, and is said
    # The bare Qt field, its description set the plain QML way: lost on Qt 6.10, kept on later Qt.
    assert d["turned on"]["bare"] in ("", "Said in QML"), d


def test_all_settings_pages_let_go_mid_making_leave_nothing_half_made(schemas, tmp_path):  # noqa: F811
    # A row given up half made leaves Qt's count of objects being made up for good, and Qt warns at quit
    # (the real-GNOME test's Close, on busy machines). Rows are finished before they go.
    r = _run(schemas, tmp_path, "let-go")
    f = r["finish"]
    assert f["rows"] > 100 and f["loadingBefore"] > 0, f
    assert f["loadingAfter"] == 0, f
    assert r["letGo"]["pages"] >= 9, r["letGo"]
    assert r["atEngineEnd"] == [], r["atEngineEnd"]
