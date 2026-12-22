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
