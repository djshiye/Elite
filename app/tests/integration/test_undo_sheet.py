"""Going back to the version before a module's update, in the real app in demo mode, with real clicks and from the keyboard:
the Updates page, the module page and the Overview, the question, the answer, and everything that can come in between.
undo_child.py says what it saw, and what a screen reader heard."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("undo_child.py")
UPDATED = "trayicons=updated:1.4:1.4.1;soundmix=updated:"
SETTINGS, SKIPS = "Your settings stay as they are.", "Elite skips 1.4.1. The next version comes by itself."
PASSWORD, LOGIN = "Your system asks for your password.", "Log out and back in to finish."
SKIPPED = "Elite skips the newer version until the next one is out. Changed your mind? The Updates page brings it back."
AGAIN = "If it’s no better, you can go back again on the Updates page."
BUSY = "Your system is installing something else right now. Try again when it is done."


@pytest.fixture
def run(schemas, tmp_path):  # noqa: F811 - the fixture's value
    return lambda scenario, **extra: run_child(CHILD, schemas, tmp_path, scenario,
                                               **{"ELITE_DEMO_UNDO": UPDATED, "ELITE_DEMO_COMMUNITY": "soundmix",
                                                  "ELITE_DEMO_INSTALL_S": "0.5", **extra})


def test_the_updates_page_lists_what_was_updated_and_can_go_back(run):
    r = run("mouse")
    assert r["rows"][1:] == ["Tray Icons 1.4.1", "Go back to 1.4…", "Updated from 1.4 yesterday",
                             "SoundMix 0.1.0", "Go back a version…", "Updated yesterday"]


    # Each button says whose it is to a screen reader.
    assert r["names"] == ["Tray Icons: Go back to 1.4…", "SoundMix: Go back a version…"]


def test_it_says_what_will_happen_before_anything_does(run):
    r = run("mouse")
    q, facts = r["question"], [SETTINGS, SKIPS, PASSWORD, LOGIN]
    assert (q["title"], q["facts"], q["buttons"]) == ("Go back to Tray Icons 1.4?", facts, ["Cancel", "Go back to 1.4"])
    assert q["focus"] == "undoGo" and q["said"] == " ".join(facts)              # a screen reader hears it all first
    assert r["still"] == [q["title"], q["said"], q["buttons"][1]]               # it never changes while you read it
    assert r["working"]["buttons"] == ["Close", "Going back…"] and r["working"]["title"] == q["title"]
    assert r["again"]["title"] == "Use Tray Icons 1.4.1 again?" and r["again"]["buttons"] == ["Cancel", "Use 1.4.1"]
    assert r["again"]["facts"][1] == "You get the newest version, and updates come by themselves again."
    # One that isn't a package needs no password, one that is off no login, and one without a number people know goes by words.
    nameless = r["nameless"]
    assert nameless["title"] == "Go back to the SoundMix from before?" and nameless["buttons"] == ["Cancel", "Go back"]
    assert nameless["facts"] == [SETTINGS, "Elite skips 0.1.0. The next version comes by itself."]


def test_done_says_what_is_left_to_do_and_a_screen_reader_hears_it(run):
    r = run("mouse")
    done, newest, off = r["done"], r["newest"], r["off"]
    assert (done["title"], done["subtitle"], done["note"]) == ("Tray Icons is back to 1.4", LOGIN, [SKIPPED])
    assert done["heard"] == [f"Tray Icons is back to 1.4. {LOGIN} {SKIPPED}"] and done["facts"] is None
    assert done["buttons"] == ["Later", "Log out…"] and done["main"] == ["undoLogOut"] and done["focus"] == "undoLogOut"
    # That one never stopped running, and the other is off: no login for nothing.
    for now, title, text, note in ((newest, "Tray Icons 1.4.1 is installed again",
                                    "GNOME never stopped running that version, so there is nothing else to do.", AGAIN),
                                   (off, "SoundMix is back to the version before",
                                    "It’s turned off, so there is nothing else to do.", SKIPPED)):
        assert (now["title"], now["subtitle"], now["note"]) == (title, text, [note])
        assert now["buttons"] == ["Done"] and now["main"] == ["undoClose"] and now["focus"] == "undoClose"
        assert now["heard"] == [f"{title}. {text} {note}"]


def test_after_later_it_says_that_the_other_one_still_runs(run):
    r = run("mouse")
    after, waiting = r["after"], "You went back from 1.4.1. Version 1.4 starts when you log in."
    assert after["rows"][1:5] == ["Tray Icons 1.4", "Use 1.4.1 again…", "Log out…", waiting]
    assert after["version"] == "1.4" and after["focus"] == "useNewest-trayicons"       # the button that opened it
    assert after["points"] == ["Before undoing Tray Icons 1.4.1"]
    assert sorted(r["card"]) == sorted(["Elite skips Tray Icons 1.4.1", waiting, "Use 1.4.1 again…", "Log out…"])
    assert r["asked"] == ["log out"] * 3                       # the sheet's button, the row's and the card's
    assert r["end"] == {"version": "1.4.1", "card": False}


def test_closing_the_sheet_does_not_stop_it(run):
    r = run("closing", ELITE_DEMO_INSTALL_S="1.5")
    assert r["meanwhile"] == {"rows": ["Tray Icons 1.4.1", "Going back…", "Updated from 1.4 yesterday",
                                       "SoundMix 0.1.0", "Go back a version…", "Updated yesterday"], "busy": [True, False]}
    assert r["other"] == {"toast": "Tray Icons is still being changed. Try again when it’s done.", "warns": True, "sheet": False}
    assert (r["finished"]["toast"], r["finished"]["warns"]) == (f"Tray Icons is back to 1.4. {LOGIN}", False)
    assert r["finished"]["phase"] == "" and r["finished"]["rows"][1] == "Tray Icons 1.4"
    # Opened again meanwhile: how it goes, not the question once more.
    assert r["asks"] == r["again"]["title"] == "Use Tray Icons 1.4.1 again?" and r["again"]["buttons"] == ["Close", "Installing…"]
    assert r["done"]["title"] == "Tray Icons 1.4.1 is installed again"


def test_closing_the_window_does_not_stop_it_either(run):
    assert run("closing", ELITE_DEMO_INSTALL_S="1.5")["told"] == [["trayicons", "Tray Icons is back to 1.4", LOGIN]]


def test_closing_the_password_dialog_leads_back_to_the_question(run):
    r = run("answers", ELITE_DEMO_UNDO_ANSWER="cancel")
    assert (r["answer"]["title"], r["answer"]["subtitle"], r["answer"]["focus"]) == ("Go back to Tray Icons 1.4?", "", "undoGo")
    assert r["answer"]["buttons"] == ["Cancel", "Go back to 1.4"] and r["same"] is True


def test_a_failure_says_why_and_can_be_tried_again(run):
    r = run("answers", ELITE_DEMO_UNDO_ANSWER="busy")
    failed = r["answer"]
    assert (failed["title"], failed["subtitle"]) == ("Tray Icons couldn’t go back", BUSY)
    assert failed["heard"] == [f"Tray Icons couldn’t go back. {BUSY}"]
    assert failed["buttons"] == ["Copy details", "Close", "Try again"] and failed["focus"] == "undoRetry"
    assert "could not lock database" in r["copied"]
    assert r["retrying"]["buttons"] == ["Close", "Going back…"] and r["retrying"]["focus"] == "undoGo"
    assert r["line"] == {"text": f"Tray Icons couldn’t go back. {BUSY}", "warns": True} and r["same"] is True


def test_another_version_by_now_asks_anew(run):
    """You get the version you agreed to, or a new question."""
    r = run("answers", ELITE_DEMO_UNDO_ANSWER="changed")
    asks, why = r["answer"], "Tray Icons 1.4.2 is installed by now, so nothing was changed."
    assert (asks["title"], asks["subtitle"]) == ("Go back to Tray Icons 1.4.1?", why)
    assert asks["facts"][1] == "Elite skips 1.4.2. The next version comes by itself." and asks["focus"] == "undoGo"
    assert asks["heard"] == [f"{why} Go back to Tray Icons 1.4.1?"] and r["then"] == "Tray Icons is back to 1.4.1"


@pytest.mark.parametrize("state, title, text", [
    ("error:TypeError: x is undefined", "Tray Icons stopped working", "It runs into an error. It was updated from 1.4 "
     "yesterday, so going back may help. GNOME also starts it again when you log in."),
    ("outdated", "Tray Icons needs an update", "Version 1.4.1 doesn’t support GNOME 51 yet. It was updated from 1.4 yesterday: "
     "go back to that one, or wait for the next update.")])
def test_a_module_that_stopped_working_offers_it_first(run, state, title, text):
    r = run("broken", ELITE_DEMO_STATES=f"trayicons={state}")
    for card in (r["overview"], r["page"]):
        assert card[:2] == [title, text] and "Go back to 1.4…" in card
    assert r["main"] == ["goBack-trayicons"]                        # one main button
    assert r["asks"] == r["from repair"] == "Go back to Tray Icons 1.4?"
    assert "Go back to 1.4…" in r["repair"] and not any("elite undo" in t for t in r["repair"])
    assert r["busy"] == [True, "Going back…"]
    # What failed is gone; the version before starts at the next login.
    assert r["after"]["broken"] is None and r["after"]["relogin"][0] == "Log out to finish loading Tray Icons"
    assert "Log out…" not in r["after"]["skipping"]                 # the other card has it


def test_from_the_keyboard_and_the_focus_never_gets_lost(run):
    r = run("keys")
    assert r["row"] == "Go back to 1.4…" and r["focus"] == ["undoGo", "moduleMore", "undoLogOut", "moduleMore"]
    assert r["after"] == {"shown": True, "ring": True, "gone": True}


def test_the_focus_stays_when_the_page_changes_under_it(run):
    r = run("focus")
    assert r["came"] == r["went"] == "goBack-trayicons"             # other rows come and go
    assert r["row gone"] == "Updates"                               # its own row went: the page's title
    # A page that a notification asked for meanwhile: its title, never its on/off switch.
    assert r["from outside"] == ["Spawn", "Heading"]


def test_a_double_click_does_not_answer_the_question(run):
    r = run("hasty")
    assert (r["phase"], r["then"]) == ("", "SoundMix is back to the version before")


def test_update_now_and_an_undo_wait_for_each_other(run):
    r = run("updating", ELITE_DEMO_INSTALL_S="1.5")
    assert r["update"] == {"toast": "Tray Icons is still being changed. Try again when it’s done.", "warns": True, "phase": "idle"}
    assert r["undo"] == {"toast": "Updates are still being installed. Try again when that’s done.", "warns": True, "sheet": False}


def test_back_once_more_skips_both(run):
    r = run("further", ELITE_DEMO_UNDO="trayicons=skips:1.4.1:1.4:1.3", ELITE_DEMO_INSTALL_S="1.5")
    assert r["section"] == "Skipped updates" and r["asks"]["title"] == "Go back to Tray Icons 1.3?"
    assert r["asks"]["facts"][1] == "Elite skips 1.4 and 1.4.1. The next version comes by itself."
    assert r["again"]["title"] == r["asks"]["title"] and r["again"]["buttons"] == ["Close", "Going back…"]


def test_on_arch_the_next_version_comes_with_the_system(run):
    r = run("arch", ELITE_DEMO_UNDO="trayicons=skips:1.4.1:1.4::1.4.2;clipperino=updated:2.0.2:2.0.3")
    assert r["rows"][1:4] == ["Tray Icons 1.4", "Use 1.4.2…", "You went back from 1.4.1. Version 1.4.2 is out now."]
    assert r["asks"]["title"] == "Use Tray Icons 1.4.2?" and r["asks"]["buttons"] == ["Cancel", "Use 1.4.2"]
    assert r["asks"]["facts"][1] == "You get the newest version, and updates come with your system again."
    assert r["back"][1] == "Elite skips 2.0.3. The next version comes with your system updates."


def test_large_text_in_the_smallest_window(run):
    r = run("large")
    for part in ("list", "two"):                                    # one button in a row, and two
        x, y, w, h = r[part]["card"]
        for (bx, by, bw, bh), (_wx, wy, ww, wh) in zip(r[part]["buttons"], r[part]["words"], strict=True):
            assert x < bx and bx + bw < x + w and y < by and by + bh < y + h
            assert wy + wh <= by and ww > w * 0.7                   # under the words, which have the whole row
    (fx, fy, fw, fh), buttons = r["sheet"]["facts"], r["sheet"]["buttons"]
    assert all(b[0] >= fx and b[0] + b[2] <= fx + fw and b[1] >= fy + fh for b in buttons)
