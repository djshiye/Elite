"""Going back to the version before a module's update, in the real app in demo mode, with real clicks and from the keyboard:
the Updates page, the module page and the Overview, the question, the answer, and everything that can come in between.
undo_child.py says what it saw."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("undo_child.py")
UPDATED = "trayicons=updated:1.4:1.4.1;extension-list=updated:"
FACTS = ["Your settings stay as they are.", "Elite skips 1.4.1. The next version comes by itself.",
         "Your system asks for your password.", "Log out and back in to finish."]


@pytest.fixture
def run(schemas, tmp_path):  # noqa: F811 - the fixture's value
    return lambda scenario, **extra: run_child(CHILD, schemas, tmp_path, scenario,
                                               **{"ELITE_DEMO_UNDO": UPDATED, "ELITE_DEMO_INSTALL_S": "0.5", **extra})


def test_the_updates_page_lists_what_was_updated_and_can_go_back(run):
    assert run("mouse")["rows"][1:] == ["Tray Icons 1.4.1", "Go back to 1.4…", "Updated from 1.4 yesterday",
                                        "Extension List 51", "Go back to the version before…", "Updated yesterday"]


def test_it_says_what_will_happen_before_anything_does(run):
    r = run("mouse")
    q = r["question"]
    assert (q["title"], q["facts"], q["buttons"]) == ("Go back to Tray Icons 1.4?", FACTS, ["Cancel", "Go back to 1.4"])
    assert q["focus"] == "undoGo" and q["said"] == " ".join(FACTS)              # a screen reader hears it all first
    assert r["working"]["buttons"] == ["Close", "Going back…"] and r["working"]["title"] == q["title"]
    # One that isn't a package needs no password, and one without a number people know goes by words.
    nameless = r["nameless"]
    assert nameless["title"] == "Go back to the Extension List from before?" and nameless["buttons"] == ["Cancel", "Go back"]
    assert not any("password" in f for f in nameless["facts"])


def test_done_and_back_again(run):
    r = run("mouse")
    done, after = r["done"], r["after"]
    assert (done["title"], done["said"]) == ("Tray Icons is back to 1.4", "Log out and back in to finish.")
    assert done["buttons"] == ["Later", "Log out…"] and done["focus"] == "undoLogOut" and done["facts"] is None
    assert after["rows"][1:4] == ["Tray Icons 1.4", "Use 1.4.1 again…", "You went back from 1.4.1. The next version comes by itself."]
    assert after["version"] == "1.4" and after["focus"] == "useNewest-trayicons"       # the button that opened it
    assert after["points"] == ["Before going back to Tray Icons 1.4"]
    assert r["card"][0] == "Elite skips Tray Icons 1.4.1"
    assert r["again"]["title"] == "Use Tray Icons 1.4.1 again?" and r["again"]["buttons"] == ["Cancel", "Use 1.4.1"]
    assert r["newest"]["title"] == "Tray Icons 1.4.1 is installed again" and r["end"] == {"version": "1.4.1", "card": False}


def test_closing_the_sheet_does_not_stop_it(run):
    r = run("closing", ELITE_DEMO_INSTALL_S="1.5")
    assert r["other"] == {"toast": "Tray Icons is still being changed. Try again when it’s done.", "sheet": False}
    assert r["finished"]["toast"] == "Tray Icons is back to 1.4. Log out and back in to finish."
    assert r["finished"]["phase"] == "" and r["finished"]["rows"][1] == "Tray Icons 1.4"
    # Opened again meanwhile: how it goes, not the question once more.
    assert r["asks"] == r["again"]["title"] == "Use Tray Icons 1.4.1 again?" and r["again"]["buttons"] == ["Close", "Installing…"]
    assert r["done"]["title"] == "Tray Icons 1.4.1 is installed again"


def test_closing_the_password_dialog_leads_back_to_the_question(run):
    r = run("answers", ELITE_DEMO_UNDO_ANSWER="cancel")
    assert (r["answer"]["title"], r["answer"]["focus"]) == ("Go back to Tray Icons 1.4?", "undoGo")
    assert r["answer"]["buttons"] == ["Cancel", "Go back to 1.4"] and r["same"] is True


def test_a_failure_says_why_and_can_be_tried_again(run):
    r = run("answers", ELITE_DEMO_UNDO_ANSWER="busy")
    failed = r["answer"]
    assert failed["title"] == "Tray Icons couldn’t go back"
    assert failed["said"] == "Your system is installing something else right now. Try again when it is done."
    assert failed["buttons"] == ["Copy details", "Close", "Try again"] and failed["focus"] == "undoRetry"
    assert "could not lock database" in r["copied"]
    assert r["retrying"]["buttons"] == ["Close", "Going back…"] and r["retrying"]["focus"] == "undoGo"
    assert r["same"] is True


def test_a_module_that_stopped_working_offers_it_first(run):
    r = run("broken", ELITE_DEMO_STATES="trayicons=error:TypeError: x is undefined")
    for card in (r["overview"], r["page"]):
        assert card[0] == "Tray Icons stopped working" and "Go back to 1.4…" in card
        assert card[1].startswith("It runs into an error. It was updated from 1.4 yesterday, so going back may help.")
    # What failed is gone; the version before starts at the next login.
    assert r["after"]["error"] is None and r["after"]["relogin"][0] == "Log out to finish loading Tray Icons"


def test_from_the_keyboard_and_the_focus_never_gets_lost(run):
    r = run("keys")
    assert r["row"] == "Go back to 1.4…" and r["focus"] == ["undoGo", "moduleMore", "undoLogOut", "moduleMore"]
    assert r["after"] == {"shown": True, "ring": True, "gone": True}


def test_large_text_in_the_smallest_window(run):
    r = run("large")
    x, y, w, h = r["list"]["card"]
    for bx, by, bw, bh in r["list"]["buttons"]:
        assert x < bx and bx + bw < x + w and y < by and by + bh < y + h
    (fx, fy, fw, fh), buttons = r["sheet"]["facts"], r["sheet"]["buttons"]
    assert all(b[0] >= fx and b[0] + b[2] <= fx + fw and b[1] >= fy + fh for b in buttons)
