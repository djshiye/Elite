"""The setting controls, worked with real input (keys and mouse clicks sent to the window) in the real app in
demo mode, as the GTK app's rows were: a switch, a segmented control and a drop-down, a stepper, a whole-number
slider and a decimal slider, a text field, a list of text, the per-row reset button, and a write that fails.
The child, controls_child.py, says what it saw."""
from pathlib import Path

import pytest

from ._child import run_child
from .test_app_boot import schemas  # noqa: F401 - a fixture

CHILD = Path(__file__).with_name("controls_child.py")


def _run(schemas, tmp_path, scenario, **extra):  # noqa: F811 - the fixture's value
    return run_child(CHILD, schemas, tmp_path, scenario, **extra)


def test_a_switch_toggles_with_space_and_back(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "switch")["switch"]
    assert s["before"] == {"stored": True, "checked": True, "reset": False}
    assert s["off"]["stored"] is False and s["off"]["checked"] is False
    assert s["backOn"]["stored"] is True and s["backOn"]["checked"] is True


def test_the_reset_button_shows_only_for_a_changed_value_and_puts_the_default_back(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "switch")["switch"]
    assert s["before"]["reset"] is False                  # Elite's default: no button
    assert s["off"]["reset"] is True
    assert s["backOn"]["reset"] is False                  # back at the default by hand: hidden again
    assert s["offAgain"]["reset"] is True
    assert s["afterReset"] == {"stored": True, "checked": True, "reset": False}


def test_a_choice_picked_in_a_segmented_control_is_stored(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "choices")["segmented"]
    assert s["before"] != s["target"]
    assert s["stored"] == s["target"] and s["shownAs"] == s["target"]


def test_a_choice_picked_in_a_drop_down_is_stored(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "choices")["dropdown"]
    assert s["entries"] == 1, s
    assert s["stored"] == s["target"] and s["shownAs"] == s["label"]
    # Focus stays on the box while its list is open, so the list's entries are said instead (review
    # round 11): the highlighted one as the list opens, and the box's choice when it closes.
    assert ", current, " in s["saidOnOpen"] and s["saidOnOpen"].endswith(f" of {s['choices']}"), s
    assert s["saidOnClose"] == f"{s['name']}, {s['label']}", s


def test_a_module_pages_more_menu_takes_focus_as_it_opens_and_gives_it_back(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "choices")["moreMenu"]          # review round 11: it opened silently
    assert s["onOpen"]["name"] == "Dash to Panel’s project page, opens in your browser", s
    assert s["onClose"]["object"] == "More for Dash to Panel", s


def test_a_stepper_moves_the_stored_number_by_one_with_up_and_with_its_plus_button(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "numbers")["stepper"]
    assert s["afterUp"] == s["before"] + 1
    assert s["afterPlus"] == s["before"] + 2


def test_a_stepper_moves_by_the_settings_own_step(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "stepsize")["bigStep"]
    assert s["step"] == 100
    assert s["after"] == s["before"] + s["step"]


def test_a_whole_number_slider_moves_by_its_step_with_an_arrow_key(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "numbers")
    s = r["intSlider"]
    assert s["step"] == 1 and s["after"] == s["before"] + 1
    assert s["text"] == f"{s['after']}%" and s["text"] in s["labels"]


def test_a_decimal_slider_moves_by_its_step_and_shows_the_value_beside_it(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "numbers")["doubleSlider"]
    assert s["labelsBefore"] == ["40%"]
    assert s["after"] == pytest.approx(s["before"] + s["step"]) == pytest.approx(0.41)
    assert s["text"] == "41%" and s["labels"] == ["41%"]


def test_home_end_and_page_keys_move_a_slider_to_its_ends_and_by_a_tenth(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "slider-keys")["sliderKeys"]
    lo, hi, page = s["min"], s["max"], max(s["step"], round((s["max"] - s["min"]) / 10 / s["step"]) * s["step"])
    assert s["end"] == [hi, f"{hi}%"] and s["home"] == [lo, f"{lo}%"]
    assert s["pageUp"][0] == lo + page and s["pageUp2"][0] == min(hi, lo + 2 * page)
    assert s["pageDown"][0] == min(hi, lo + 2 * page) - page


def test_typed_text_is_stored_and_an_app_is_shown_by_name(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "text")
    s = r["text"]
    assert s["before"] == "Apps" and s["whileTyping"] == "Apps"      # nothing is written while typing
    assert s["stored"] == "Launcher" and s["shown"] == "Launcher" and s["reset"] is True
    # Never an empty box, and never a file name: with none set it says what happens then.
    site, a = "GNOME Extensions website", r["app"]
    assert a["shown"] == [site, "Some Tool (not installed)", "Settings"]
    assert a["entries"] == [[site, "Files"], [site, "Some Tool (not installed)"], [site, "Files"]]
    # The open list shows its longest entry whole, whatever is in the box.
    assert [site, False] in a["list"] and not any(cut for _, cut in a["list"]), a["list"]
    # In a list of apps too, with the exact id beside it.
    assert a["removes"] == ["Remove Telegram Desktop", "Remove Spotify Client", "Remove qBittorrent", "Remove Files"]
    assert sorted(t.split(" · ")[1] for t in a["ids"]) == ["com.spotify.Client", "org.qbittorrent.qBittorrent", "org.telegram.desktop"]


def test_a_list_of_text_takes_new_items_and_drops_one_and_never_stores_an_empty_one(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "list")["list"]
    assert "error" not in s, s
    assert s["kind"] == "strv" and s["before"] == []
    assert s["afterTwo"] == ["alpha", "beta"]
    assert s["afterEmpty"] == ["alpha", "beta"] and s["fieldAfterAdd"] == ""    # empty and blank: nothing added
    assert s["afterRemove"] == ["beta"] and s["shown"] == ["Remove beta"]


def test_a_failed_write_names_the_setting_and_shows_the_stored_value_again(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "failed")
    sw = r["failedSwitch"]
    assert sw["toast"] == f"{sw['title']}: Permission denied."
    assert sw["checkedBefore"] is True and sw["stored"] is True and sw["checked"] is True    # it flipped back
    assert sw["reset"] is False
    tx = r["failedText"]
    assert tx["toast"] == f"{tx['title']}: Permission denied."
    assert tx["stored"] == "Apps" and tx["shown"] == "Apps"


def test_a_value_the_module_would_reject_is_refused_with_a_warning(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "refused")
    assert "error" not in r, r
    s = r["refused"]
    assert s["setHold"] == "" and s["hold"] == s["before"] - 1
    assert s["toast"] == f"{s['title']}: Hold must be shorter than Direction lock, or Wheelguard can't use the settings."
    assert s["warning"] is True                                   # a warning sign, not the check mark
    assert s["stored"] == s["before"] and s["knob"] == s["before"]  # nothing written; the slider went back
    assert s["text"].startswith(str(s["before"]))


def test_a_colour_with_an_opacity_shows_it_and_keeps_it(schemas, tmp_path):  # noqa: F811
    # Dash to Panel's hover highlight is white at 10%, stored as CSS: it reads as that, not as black.
    s = _run(schemas, tmp_path, "colour")["cssColour"]
    assert s["before"] == "rgba(238, 238, 236, 0.1)"
    assert s["alpha"] is True and s["shown"] == "#EEEEEC · 10%" and s["checker"] is True
    assert s["opacityShown"] is True
    assert s["afterOpacity"] == "rgba(238,238,236,0.110)"          # one step of the Opacity slider
    assert s["afterSwatch"] == "rgba(143,168,200,0.110)"           # a swatch changes the colour, not the opacity
    assert s["closedAfterSwatch"] is True and s["shownAfterSwatch"] == "#8FA8C8 · 11%"
    assert s["codeShown"] == "#8FA8C8"                    # in capitals, as the row shows it (review round 10)
    # Focus is in the palette as soon as it opens, the first time too (review round 11): on the code field
    # when no swatch is the colour, on the current swatch when one is, named in words and said as current.
    assert s["focusOnOpen"]["object"] == "colourCode", s["focusOnOpen"]
    assert s["focusOnReopen"] == {"object": "#8fa8c8", "name": "Soft blue, #8FA8C8, current"}, s["focusOnReopen"]
    assert s["afterPlainCode"] == "rgba(53,132,228,0.110)"         # a plain code keeps the opacity too
    assert s["afterCode"] == "rgb(10,20,30)" and s["checkerWhenOpaque"] is False


def test_a_plain_colour_has_no_opacity_and_takes_any_code_as_hex(schemas, tmp_path):  # noqa: F811
    s = _run(schemas, tmp_path, "colour")["hexColour"]
    assert s["before"] == "#5294e2" and s["alpha"] is False and s["shown"] == "#5294E2"
    assert s["opacityShown"] is False
    assert s["seeThroughRefused"] is True and s["afterRefused"] == "#5294e2"
    assert s["cssAccepted"] is True and s["afterCode"] == "#0a141e"


def test_a_css_code_that_is_not_css_says_what_to_type(schemas, tmp_path):  # noqa: F811
    # Spawn's own colour is edited as CSS. A code that isn't CSS shows the error beside the field and
    # gives it to a screen reader as the field's description; once it is CSS again, the description goes.
    s = _run(schemas, tmp_path, "colour")["cssField"]
    assert s["fields"] == 1
    assert s["goodDescription"] == ""
    assert s["bad"] is True and s["errorShown"] is True
    assert s["badDescription"] == "Use rgb(), rgba(), #RRGGBB or transparent."
    assert s["fixedDescription"] == ""
