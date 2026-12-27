"""What the app says when something is wrong, in the real app in demo mode: one card for each cause on the Overview, one
answer wherever you look, a way on from every card, and nothing claimed before it is known. attention_child.py says what
it saw."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("attention_child.py")
ALL = ("fedora-glass", "everbar", "spawn", "trayicons", "clipperino", "wheelguard", "soundmix")


@pytest.fixture
def run(schemas, tmp_path):  # noqa: F811 - the fixture's value
    return lambda scenario, **extra: run_child(CHILD, schemas, tmp_path, scenario, **extra)


def test_modules_that_wait_for_a_login_are_one_card_and_the_map_stays_in_view(run):
    r = run("overview", ELITE_DEMO_STATES=";".join(f"{mid}=needs-relogin" for mid in ALL), ELITE_DEMO_UPDATES="current")
    assert [c["name"] for c in r["cards"]] == ["problems-needs-relogin"], r["cards"]
    assert r["cards"][0]["title"] == "Log out to finish loading seven modules"
    assert r["sentence"] == "Log out to finish loading seven modules."
    top, window = r["map"]
    assert top < window / 2, r["map"]


def test_cards_are_gathered_by_cause_and_name_their_modules(run):
    r = run("overview", ELITE_DEMO_UPDATES="current",
            ELITE_DEMO_STATES="spawn=error;clipperino=error;wheelguard=needs-relogin")
    cards = {c["name"]: c for c in r["cards"]}
    assert set(cards) == {"problems-error", "problem-wheelguard"}, r["cards"]
    both = cards["problems-error"]
    assert both["title"] == "Two modules stopped working" and both["body"].startswith("Spawn and Clipperino ran into")
    assert {"Log out…", "Details", "Copy errors"} <= set(both["buttons"])


def test_two_cards_never_have_the_same_title(run):
    r = run("overview", ELITE_DEMO_UPDATES="current",
            ELITE_DEMO_COMMUNITY="clipperino,trayicons",
            ELITE_DEMO_STATES="spawn=outdated;clipperino=outdated;trayicons=outdated;wheelguard=outdated")
    assert sorted(c["title"] for c in r["cards"]) == ["Two modules need an update",
                                                      "Two modules wait for an update from their authors"]


def test_a_module_whose_settings_cant_be_read_is_not_called_working(run):
    r = run("unreadable", ELITE_DEMO_UPDATES="current")
    assert "working" not in r["sentence"] and "Wheelguard needs attention." in r["sentence"], r["sentence"]
    assert [c["buttons"] for c in r["cards"] if "Wheelguard" in c["title"]] == [["Check and repair…"]], r["cards"]


def test_a_missing_modules_page_leads_to_check_and_repair(run):
    r = run("missing", ELITE_DEMO_STATES="trayicons=not-installed")
    assert [(c["title"], c["primary"]) for c in r["cards"]] == [("Tray Icons isn’t installed", ["Check and repair…"])]
    assert r["switch"] is False and r["back on"] == "trayicons"


def test_an_outdated_module_gets_the_same_answer_everywhere(run):
    r = run("outdated", ELITE_DEMO_STATES="clipperino=outdated;spawn=outdated", ELITE_DEMO_COMMUNITY="clipperino",
            ELITE_DEMO_UPDATES="current")
    # A community module: only its author can help. One of Elite's: an update brings it.
    community, own = r["clipperino"][0], r["spawn"][0]
    assert "Its author has to release one that does." in community["body"] and "See updates" not in community["buttons"]
    assert "The next Spawn update brings one that does." in own["body"] and "See updates" in own["buttons"]
    told = " ".join(c["body"] for c in r["overview"])
    assert "Its author has to release one that does." in told and "The next Spawn update brings one that does." in told, told


def test_the_menu_is_in_three_groups(run):
    assert run("menu")["entries"] == ["updates", "repair", "|", "save-setup", "load-setup", "same", "restore", "|",
                                      "shortcuts", "about"]


def test_no_sheet_is_made_before_it_is_opened(run):
    r = run("later", ELITE_DEMO_TAKEOVER="1")
    assert r["at start"] == []
    assert set(r["after"]) == {"shortcuts", "about", "same", "restore", "repair", "takeover"}


def test_a_closed_password_dialog_is_a_cancelled_update_not_a_failed_one(run):
    r = run("cancelled", ELITE_DEMO_UPDATES="1", ELITE_DEMO_UPDATE_ANSWER="cancel")
    assert (r["phase"], r["toast"], r["warns"]) == ("idle", "Update cancelled. Nothing was changed.", False)
    assert r["still"] == [True, True] and not any("couldn’t" in w for w in r["words"])


def test_each_panel_says_what_it_is_about_and_its_news_once(run):
    r = run("spoken", ELITE_DEMO_TAKEOVER="1", ELITE_DEMO_CLASH="1", ELITE_DEMO_INSTALL_S="0.4",
            ELITE_DEMO_STATES="clipperino=not-installed", ELITE_DEMO_COMMUNITY="clipperino")
    # Close is the only button there: the shortcuts are heard as it opens, or never.
    assert "Search settings: Ctrl+F." in r["shortcuts"]["opens"] and "Scroll the page: Up or Down." in r["shortcuts"]["opens"]
    assert r["about"]["opens"].startswith("Version ") and "Elite took these over" in r["takeover"]["opens"]
    assert [r[n]["heard"] for n in ("shortcuts", "about", "takeover")] == [[], [], []]
    found = r["repair"]["heard"]
    assert len(found) == 1 and found[0].startswith("Elite found two things it can fix.") and "Clipperino" in found[0], found
    assert [t for t in r["fixed"] if t.startswith("Repair finished. ")] == r["fixed"][-1:], r["fixed"]


def test_arch_is_told_to_wait_when_the_next_gnome_comes_too_early(run):
    r = run("wait", ELITE_DEMO_UPDATES="arch", ELITE_DEMO_NEXT_GNOME="52")
    card = next(c for c in r["overview"] if c["name"] == "waitCard")
    assert card["title"] == "Wait with your next system update" and "brings GNOME 52" in card["body"]
    assert "brings GNOME 52" in r["updates"][0] and r["sentence"] == "Wait with your next system update."


def test_nothing_is_claimed_about_the_modules_before_it_is_known(run):
    r = run("slow", ELITE_DEMO_UPDATES="current")
    assert r["first"] == ["Checking your modules…", [], ["checking"]]
    assert r["page"] == [[], False, ["Checking…"]]          # no warning, and no switch that is on or off
    assert r["then"] == "SoundMix is off. Everything else is on and working."


# ---------------------------------------------------------------- "Switch Dash to Panel to Everbar?"
def test_people_with_the_old_extensions_are_asked_and_yes_switches(run):
    r = run("switch", ELITE_DEMO_OFFER="1", ELITE_DEMO_UPDATES="current")
    assert (r["title"], r["focus"], r["picture"]) == ("Switch Dash to Panel to Everbar?", "switchGo", True)
    assert r["buttons"] == ["Keep what I have", "Switch to Everbar"]
    told = " ".join(r["facts"])
    for words in ("Dash to Panel, Just Perfection, Deja Window and Extension List", "Your settings move with you",
                  "removed for good at your next login"):
        assert words in told and words in r["said"], (words, told, r["said"])
    assert r["keep"][0] == "If you keep what you have" and "without settings pages in Elite" in r["keep"][1]
    assert r["keep"][1] in r["said"]
    assert r["after"] == [None, True]


def test_a_system_package_comes_with_the_command_that_removes_it(run):
    r = run("switch", ELITE_DEMO_OFFER="1", ELITE_DEMO_OFFER_PACKAGE="1", ELITE_DEMO_UPDATES="current")
    head, text = r["package"][:2]
    assert head == "Dash to Panel is installed for everyone on this computer" and "only turns that copy off" in text
    assert "sudo dnf remove gnome-shell-extension-dash-to-panel" in r["said"] and text in r["said"]


def test_the_old_ones_are_said_to_be_removed_once_they_are(run):
    for demo, body, line, saved in (("everbar", "The old ones are removed.", "The old ones are removed.", False),
                                    ("everbar-saved", "The old ones go once Everbar has started.", "Put back brings", True)):
        r = run("replaced", ELITE_DEMO_TAKEOVER=demo, ELITE_DEMO_UPDATES="current")
        card = r["card"]
        assert card["title"] == "Everbar now does the work of four extensions" and card["body"].endswith(body)
        assert any(line in t for t in r["sheet"]) and ("Saved copies" in r["sheet"]) == saved
        assert ("Put back" in r["sheet"]) == saved and r["sheet"].count("Now part of Everbar") == 4


def test_one_old_extension_is_named_alone(run):
    r = run("switch", ELITE_DEMO_OFFER="deja-window", ELITE_DEMO_UPDATES="current")
    assert (r["title"], r["buttons"][0]) == ("Switch Deja Window to Everbar?", "Keep Deja Window")
    assert "They" not in r["said"] and "Just Perfection" not in r["said"]


def test_a_yes_that_waits_for_the_login_offers_to_log_out(run):
    r = run("switch_later", ELITE_DEMO_OFFER="1", ELITE_DEMO_OFFER_LATER="1", ELITE_DEMO_UPDATES="current")
    title, said, heard, no_question, answer = r["then"]
    assert title == "Everbar takes over when you log in again" and "stays as it is" in said
    assert heard == [f"{title}. {said}"] and no_question and answer == "yes"


def test_a_no_is_kept_and_the_page_offers_it(run):
    r = run("switch_keep", ELITE_DEMO_OFFER="1", ELITE_DEMO_UPDATES="current")
    assert r["answer"] == "no"
    assert r["button"] == "Switch to Everbar" and r["again"] == "Switch Dash to Panel to Everbar?"
    card = r["page"][0]
    assert card["title"] == "Everbar is ready when you are" and card["primary"] == ["Switch to Everbar"]
    assert card["body"].startswith("You use Dash to Panel, Just Perfection")


def test_closed_without_an_answer_it_asks_another_time(run):
    r = run("switch_escape", ELITE_DEMO_OFFER="1", ELITE_DEMO_UPDATES="current")
    assert r["again"] is False and r["answer"] == ""
