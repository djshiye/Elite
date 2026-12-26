"""Every page scrolls with the keyboard, wherever the focus is, and controls that use the same keys keep them.
controls_child.py says what it saw (scenario "scroll")."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("controls_child.py")


@pytest.fixture(scope="module")
def seen(schemas, tmp_path_factory):  # noqa: F811 - the fixture's value
    return run_child(CHILD, schemas, tmp_path_factory.mktemp("keys"), "scroll")["scroll"]


def test_before_anything_has_the_focus(seen):
    nowhere, to_end, home, page_down = seen["nowhere"]
    assert nowhere is True and to_end is True and home == 0 and page_down > 300


def test_end_goes_to_the_very_end_of_a_long_list(seen):
    at, bottom = seen["longList"]
    assert at == bottom > 2000


def test_the_scroll_bar_wins_over_end(seen):
    pressed, dragged, later, bottom = seen["dragged"]
    # It stays where the drag put it. A row above that is made meanwhile, and is a line taller than the list took it
    # for, moves the number along, so that nothing moves on the screen.
    assert pressed is True and abs(later - dragged) <= 40 and later < bottom - 300


def test_from_the_sidebar_the_page_keys_scroll_and_the_page_stays(seen):
    down, up = seen["sidebar"]
    assert 0.7 * seen["view"] < down < seen["view"] and up == 0
    assert seen["samePage"] == "everbar"


def test_from_a_button_every_key_scrolls_and_the_focus_stays(seen):
    one, two, back, screen, end, home = seen["button"]
    assert one > 0 and two == 2 * one and back == one
    assert 0.7 * seen["view"] < screen - back < seen["view"]
    assert end == seen["bottom"] and home == 0
    assert seen["focusStays"] is True
    assert seen["held"] == 5 * one
    assert seen["withCtrl"] == seen["held"]


def test_controls_and_sheets_keep_their_keys(seen):
    assert seen["slider"] == [0, True]
    assert seen["stepper"] == 0
    assert seen["sheet"] == 0


def test_a_tall_pane_beside_the_settings_comes_along(seen):
    assert seen["pane"] == [True, True, True]
