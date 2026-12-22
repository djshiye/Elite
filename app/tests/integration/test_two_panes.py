"""Pages on a wide window: what the page is about (its switch and live preview) stays in view beside the settings as
they scroll, and an index goes to each group, with the mouse and the keyboard. Narrower windows keep one column.
controls_child.py says what it saw (scenario "panes")."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("controls_child.py")


@pytest.fixture(scope="module")
def seen(schemas, tmp_path_factory):  # noqa: F811 - the fixture's value
    out = run_child(CHILD, schemas, tmp_path_factory.mktemp("panes"), "panes")
    assert "error" not in out, out
    assert out["messages"] == [], out["messages"]
    return out["panes"]


def test_the_preview_and_the_switch_stay_in_view_while_the_settings_scroll(seen):
    assert seen["beside"] is True
    assert len(set(seen["stageY"])) == 1, seen["stageY"]
    assert seen["switchShown"] is True
    assert seen["compactTitle"] is False                   # the toolbar doesn't repeat a title that is in view


def test_the_index_marks_the_group_in_view_and_goes_to_the_one_clicked(seen):
    assert seen["marked"][:2] == [[0], [2]]
    assert 0 <= seen["groupY"] <= 40
    assert seen["marked"][2] == [0]                        # scrolled back by other means: the mark follows


def test_the_index_is_one_tab_stop_worked_with_the_arrow_keys(seen):
    assert seen["tabStops"] == 1
    assert seen["arrow"] == "index-1"
    assert seen["focusedRow"] == "Pinned apps"             # the first setting of "App icons"
    assert 0 <= seen["keyedGroupY"] <= 40                  # and the group is at the top, as with the mouse


def test_the_wheel_over_the_preview_scrolls_the_settings(seen):
    assert seen["wheel"] > 20


def test_tab_after_typing_in_the_filter_goes_to_the_first_setting_that_matches(seen):
    in_a_row, focused, first, shown = seen["tabAfterTyping"]
    assert in_a_row is True and focused == first and 0 < shown < 60, seen["tabAfterTyping"]


def test_all_settings_keeps_the_preview_and_reaches_its_last_group(seen):
    assert seen["allStage"] == 1
    assert seen["allMarked"] is True
    assert 0 <= seen["lastGroupY"] < seen["viewHeight"]


@pytest.fixture(scope="module")
def place(schemas, tmp_path_factory):  # noqa: F811 - the fixture's value
    out = run_child(CHILD, schemas, tmp_path_factory.mktemp("place"), "place")
    assert out["messages"] == [], out["messages"]
    return out["place"]


def test_the_modules_switch_leaves_the_settings_where_they_are(place):
    # It is close to the view's top, so the page used to scroll back to its start for it.
    at, y = place["switch"][0], place["switch"][1]
    assert at == 900 and place["switch"] == [at, y] * 3 and y >= 0, place["switch"]


def test_tab_goes_on_from_the_group_picked_with_the_mouse(place):
    at, title = place["tab"]
    assert place["picked"] > 600 and at == place["picked"]
    assert title == "Search field position"                # the first setting of "Search"


def test_a_window_that_changes_size_keeps_your_place(place):
    assert place["beside"] == [True, False, True, True, True]
    assert max(place["focus"]) - min(place["focus"]) <= 1, place["focus"]
    assert max(place["top"]) - min(place["top"]) <= 1, place["top"]
    assert place["start"] == [0, 0]


def test_a_pane_taller_than_the_window_moves_by_itself(place):
    t = place["tall"]
    assert t["over"] > 40
    assert t["down"] < 0 <= t["up"], t                     # its end, then its start again, far from the page's top
    assert t["focused"] >= 0 and t["settings"] == 700, t   # shown for the keyboard, and the settings stay


def test_at_the_pages_end_the_wheel_shows_the_end_of_a_tall_pane(place):
    e = place["end"]
    assert e["hidden"] > 0                                 # focus went to the page's last setting, and that pane stayed
    assert e["after"] <= 0 and e["settings"] == e["most"], e


def test_what_you_do_right_after_a_resize_counts_at_once(place):
    # For a moment the page keeps your place: it used to undo the wheel and a picked group while it did.
    assert place["wheel"] > 330 and place["group"] == 16, (place["wheel"], place["group"])


def test_the_control_with_focus_stays_in_view_in_a_shorter_or_narrower_window(place):
    before, after, most = place["shorter"]
    assert before > most >= after >= 0, place["shorter"]
    beside, y, whole = place["glided"]
    assert beside is False and y >= 0 and whole is True, place["glided"]


def test_a_filter_typed_while_scrolled_starts_at_the_first_match(place):
    at, first = place["filter"]
    assert at == 0 and 0 <= first < 100, place["filter"]


def test_every_setting_is_back_once_a_filter_is_cleared(place):
    # Qt before 6.11.2 mixes up an object whose keys are deleted and added again: a row was left without its setting.
    count, wrong = place["cleared"]
    assert count > 150 and wrong == [], place["cleared"]


def test_a_row_keeps_its_shape_when_its_value_changes(seen):
    # The reset arrow that appears used to push the control under the text, away from the pointer.
    assert seen["rowChanged"] is True
    (stacked, x, y), (stacked_after, x_after, y_after) = seen["rowBefore"], seen["rowAfter"]
    assert stacked is stacked_after is False
    assert x_after == x and abs(y_after - y) <= 12         # the row grows by one small line: "Elite default: Never"


def test_the_tray_preview_shows_every_icon_and_says_its_size(seen):
    # It was always drawn at 1.5x, so with more or bigger icons the first ones were cut off.
    small, big = seen["tray"]
    assert small["beside"] and big["beside"]
    assert small["room"] >= 0 and big["room"] >= 0, seen["tray"]
    assert small["drawn"] > big["drawn"] == 1, seen["tray"]
    assert small["caption"].startswith(f"Preview at {small['drawn']}x") and big["caption"].startswith("Preview at real size")


def test_a_narrower_window_keeps_one_column_without_the_index(seen):
    assert seen["oneColumn"] is True
    assert seen["narrowIndex"] == 0
