"""The richer setting controls, worked with real input in the real app in demo mode: picture choices (Spawn's menu
layout), the screen-spot picker (Just Perfection's notification position), quick picks with Custom (Clipperino's
"delete after"), and Just Perfection's preview, whose parts hide and show with a click. controls_child.py says
what it saw (scenario "richer")."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("controls_child.py")


@pytest.fixture(scope="module")
def seen(schemas, tmp_path_factory):  # noqa: F811 - the fixture's value
    out = run_child(CHILD, schemas, tmp_path_factory.mktemp("richer"), "richer")
    assert "error" not in out, out
    assert out["messages"] == [], out["messages"]
    return out


def test_a_picture_choice_stores_the_clicked_card_and_moves_with_the_arrow_keys(seen):
    s = seen["pictures"]
    assert s["afterClick"] == s["target"] and s["shownAs"] == s["target"]
    assert s["afterLeft"] == "Classic"                     # Left goes back to the first card
    assert s["focus"]["name"] == "Classic"                 # and focus goes with it


def test_picture_cards_are_radio_buttons_named_as_the_choices(seen):
    cards = seen["pictures"]["cards"]
    assert sorted(c["name"] for c in cards) == ["Classic", "Grid"]
    assert {c["role"] for c in cards} == {"RadioButton"}
    assert [c["checked"] for c in cards].count(True) == 1


def test_a_spot_on_the_screen_picker_stores_its_place_and_up_moves_to_the_row_above(seen):
    s = seen["spot"]
    assert s["afterClick"] == s["target"]
    assert s["afterUp"] == s["target"] - 3                 # bottom end -> top end, bottom start -> top start
    assert s["spot"]["role"] == "RadioButton" and s["spot"]["name"].startswith("Bottom")


def test_a_choice_that_is_not_a_place_sits_beside_the_screen(seen):
    s = seen["spot"]
    assert s["osdChoices"] == [f"spot-{n}" for n in range(10)]
    assert s["automatic"]["name"] == "Automatic" and s["automatic"]["role"] == "RadioButton"


def test_quick_picks_store_a_common_value_and_custom_opens_a_stepper_for_any_other(seen):
    s = seen["presets"]
    assert sorted(s["labels"]) == sorted(["Never", "1 day", "1 week", "1 month", "1 year", "Custom"])
    assert s["afterWeek"] == 7 and s["stepperShownAtPreset"] is False
    assert s["stepperShown"] is True
    assert s["afterUp"] == 8 and s["current"] == "custom"


def test_clicking_a_part_of_the_just_perfection_preview_hides_it_with_undo_and_a_second_click_shows_it(seen):
    s = seen["preview"]
    assert s["before"] is True
    assert s["afterClick"] is False and s["rowSwitch"] is False
    assert s["toast"] == "Clock hidden"
    assert s["afterSecond"] is True


def test_no_arrow_key_is_a_dead_end_on_the_spot_picker(seen):
    s = seen["spot"]
    assert s["osdBefore"] == 0                             # Automatic, Elite's default
    assert s["osdAfterRight"] == 1                         # Right from the last choice wraps to the first spot
    assert s["osdAfterLeft"] == 0
    assert s["osdAfterDown"] == 1 and s["osdFocus"]["name"] == "Top start"


def test_the_extension_list_preview_shows_the_buttons_its_real_menu_has(seen):
    s = seen["ignoreMenu"]
    assert s["normal"] == {"Clipperino": "settings", "Dash to Panel": "settings", "Spawn": "settings"}
    # The button says what it does: a crossed eye leaves an entry out, an open one brings it back.
    assert s["ignoring"] == {"Clipperino": "eye-off", "Dash to Panel": "eye-off", "Spawn": "eye-off", "Apps Menu": "eye"}
