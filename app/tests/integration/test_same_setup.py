"""The sheet that keeps your computers the same, in the real app in demo mode, with real clicks and from the keyboard:
picking the folder, whose setup they share, changes that arrive, entries that run commands, Undo and stopping.
same_child.py says what it saw."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("same_child.py")


@pytest.fixture(scope="module")
def seen(schemas, tmp_path_factory):  # noqa: F811 - the fixture's value
    return run_child(CHILD, schemas, tmp_path_factory.mktemp("same"), "mouse", ELITE_DEMO_SAME="1")


def test_the_overview_offers_it_and_the_sheet_offers_your_synced_folder(seen):
    assert seen["overviewOff"][0] == "Your setup on other computers" and "Keep them the same…" in seen["overviewOff"]
    assert seen["offer"] == {"title": "Keep your computers the same", "focus": "sameUse-0", "texts": ["Nextcloud", "~/Nextcloud"]}


def test_it_says_what_would_change_before_anything_does(seen):
    asks = seen["asks"]
    assert asks["title"] == "Whose setup should they share?" and asks["frost"] == seen["before"]["frost"]
    assert asks["plan"] == ["Fedora Glass", "Sets Frost and Corner radius", "Tray Icons", "Sets Icon size", "Deja Window", "Turns off"]
    # A screen reader hears it all, before the button it lands on.
    assert "This folder already has the setup of laptop. With the shared setup, this changes here:" in asks["said"]
    assert "Fedora Glass: Sets Frost and Corner radius." in asks["said"] and "Deja Window: Turns off." in asks["said"]


def test_joining_matches_the_other_computer_and_undo_takes_it_all_back(seen):
    joined, undone = seen["joined"], seen["undone"]
    assert joined["toast"] == "This computer now matches laptop" and joined["focus"] == "overviewSame"
    assert joined["frost"] == 0.55 and joined["deja"] is False and joined["card"][0] == "Kept the same as laptop"
    assert {k: undone[k] for k in ("frost", "deja", "icon")} == seen["before"]
    assert undone["files"] == ["elite-5f0c1a2b3c4d.json"]                 # only the laptop's: this one follows no longer


def test_from_the_menu_this_computers_setup_can_be_the_shared_one(seen):
    shared = seen["shared"]
    assert shared["frost"] == seen["before"]["frost"] == shared["heard"]
    assert shared["toast"] == "This computer’s setup now goes to laptop" and shared["focus"] == "mainMenuButton"


def test_entries_that_run_commands_wait_for_your_yes(seen):
    arrived = seen["arrived"]
    assert arrived["toast"] == "“Frost” now matches laptop" and arrived["same"] is True
    assert arrived["asks"][0] == "Spawn got new entries on “laptop”"
    held = seen["held"]
    assert held["title"] == "Your computers are kept the same" and held["computers"][0] == "laptop"
    assert held["texts"][0] == "Spawn got new entries on “laptop” that run commands when you pick them:"
    assert held["texts"][1] == "“System monitor” runs kitty --hold btop"
    assert held["last"][0] == "“Frost” in Fedora Glass, from laptop"
    assert seen["left"]["texts"][0].startswith("You left out these entries for Spawn from “laptop”.") and seen["left"]["card"] is False
    assert seen["swapped"]["used"] is False and "curl evil" in seen["swapped"]["texts"][1]
    assert seen["used"] is True


def test_undo_goes_to_every_computer_and_a_module_can_stay_apart(seen):
    assert seen["back"] == {"frost": seen["before"]["frost"], "heard": seen["before"]["frost"]}
    assert seen["apart"] == "All but Fedora Glass are kept the same" and seen["apartFrost"] == seen["before"]["frost"]


def test_a_computer_can_be_taken_out_and_this_one_can_stop(seen):
    assert seen["removed"]["files"] == 1 and seen["removed"]["texts"][0] == "Ready for your other computers"
    assert seen["stopped"] == {"files": [], "title": "Keep your computers the same", "icon": 30}      # its settings stay


def test_two_setups_that_meet_in_the_folder_ask_which_one_counts(schemas, tmp_path):  # noqa: F811
    r = run_child(CHILD, schemas, tmp_path, "met", ELITE_DEMO_SAME="1")
    assert r["alone"] == [] and r["card"][0] == "Whose setup should your computers share?" and r["toast"] == ""
    assert r["card"][1] == "There’s a setup from laptop in the shared folder too. Nothing is shared until you pick one."
    asks = r["asks"]
    assert asks["title"] == "Whose setup should they share?" and asks["stop"] is True
    assert "It got here after this computer had started. With the other one, this changes here:" in asks["said"]
    assert asks["plan"][:2] == ["Fedora Glass", "Sets Frost and Corner radius"]
    assert r["later"] == {"card": True, "told": False, "focus": "sameReview", "setup": "Waiting for your answer"}
    joined = r["joined"]
    assert joined["toast"] == "This computer now matches laptop" and joined["frost"] == 0.55 and joined["card"] is False
    assert joined["setup"][0] == "Kept the same as laptop" and r["undone"] == {"frost": True, "files": [True]}


def test_a_question_that_comes_up_by_itself_is_never_answered_by_a_press_meant_for_done(schemas, tmp_path):  # noqa: F811
    r = run_child(CHILD, schemas, tmp_path, "surprise", ELITE_DEMO_SAME="1")
    assert r["pressed"] == {"asked, focus": [[False, "sameClose"]], "open": True, "mode": "asking", "same": True}
    assert r["answered"] == 0.55                                          # opened to answer it, it works as ever


def test_all_of_it_works_from_the_keyboard(schemas, tmp_path):  # noqa: F811
    r = run_child(CHILD, schemas, tmp_path, "keys", ELITE_DEMO_SAME="1")
    assert r["escaped"] == {"frost": 0.4, "files": 1} and r["joined"] == 0.55 and r["kept"] is True


def test_a_folder_or_settings_that_are_gone_are_said_and_come_back(schemas, tmp_path):  # noqa: F811
    r = run_child(CHILD, schemas, tmp_path, "lost", ELITE_DEMO_SAME="1")
    assert r["missing"]["title"] == "Elite can’t find the shared folder" == r["missing"]["card"][0]
    assert r["missing"]["computers"] is False and r["found"] == "Your computers are kept the same"
    assert r["gone"]["card"][0] == "Your settings here are gone" and r["gone"]["sent"] is False       # nobody else lost theirs
    assert r["wiped"] == {"title": "Your settings here are gone", "plan": "Dash to Panel"} and r["back"] is True


def test_the_sheets_buttons_stay_inside_it_with_large_text(schemas, tmp_path):  # noqa: F811
    r = run_child(CHILD, schemas, tmp_path, "large", ELITE_DEMO_SAME="1")
    left, _y, width, _h = r["row"][3]                                     # the folder's line is as wide as the sheet's inside
    *row, _line = r["row"]
    assert len({b[1] for b in row}) == 1 and row[0][0] >= left and row[-1][0] + row[-1][2] == left + width
    *stacked, line = r["stacked"]
    assert [b[0] for b in stacked] == [line[0]] * 3 and [b[2] for b in stacked] == [line[2]] * 3
    assert stacked[0][1] < stacked[1][1] < stacked[2][1]
