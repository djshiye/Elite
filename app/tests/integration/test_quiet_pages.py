"""QuietPages (native/a11y.py) in a real Qt Quick scene: a screen reader hears nothing about a page made
out of sight until the page is first shown, and everything else, and every page once shown, reaches it as
Qt sends it. The child stands in for Qt's own bridge to the screen reader with a recording hook."""
import json
import os
import subprocess
import sys
from pathlib import Path

CHILD = Path(__file__).with_name("quiet_child.py")


def test_pages_made_out_of_sight_stay_quiet_until_shown(tmp_path):
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "QML_IMPORT_PATH")}
    env.update(QT_QPA_PLATFORM="offscreen", XDG_RUNTIME_DIR=str(runtime))
    out = subprocess.run([sys.executable, "-I", str(CHILD)], env=env, capture_output=True, text=True, timeout=120)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{out.stderr[-3000:]}"
    r = json.loads(line[7:])
    s = r["steps"]
    assert r["available"] and r["attached"] and r["installed"], r["notes"]
    # Out of sight: a page made at once, its first show, and a page made in the background.
    assert s["made_hidden"] == 0
    assert s["first_show"] == 0
    assert r["shown_after_first_show"]
    assert r["p2_made"] and s["made_in_background"] == 0 and s["any_unknown_object"] == 0
    # In sight: a part outside the pages, a list's rows (delegates have no owner), and a page once shown.
    assert s["outside_change"] == 1
    assert s["list_rows"] == 2 and s["list_row_changes"] == 2
    assert s["shown_page_rows"] == 3 and s["shown_page_row_changes"] == 3
    assert s["shown_page_change"] == 5          # the page's name, its label and its three rows
    assert s["shown_page_hidden"] > 0
    # A popup while closed is out of the window: nothing about its parts gets through (a screen reader that
    # heard of one then found it in no window, and searched the whole window on every key once it opened).
    # Open, its parts are heard: the code line and the two swatches.
    assert s["closed_popup"] == 0 and s["closed_again"] == 0
    assert s["open_popup"] == 3
    # The quiet was the hook's doing: without it, the same page tells the screen reader everything.
    assert not r["installed_after_close"]
    assert s["made_hidden_without_hook"] > 0
    assert "QML" not in out.stderr and "Warning" not in out.stderr, out.stderr[-2000:]
