"""The app's render budget, from Qt Quick's own scene graph statistics (QSG_RENDERER_DEBUG=render), so it does
not depend on the machine: in any one frame of the launch and of each page change, how many draw batches the
window asks for and how many extra render passes (layers and effect steps) come before it, both under a
ceiling; effect passes in one frame of a page change, never in every frame of its motion; and blur only ever
on glass (the preview stages' and the desktop map's), never on anything else, with the stages' glass blurring
nothing at Elite's default frost of 0.

Drawn with OpenGL (Mesa's software rasterizer, in an X window under Xvfb), as test_glass.py explains: Qt
Quick's own software renderer has no batches and draws no effects."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from .test_app_boot import _env, _noise, schemas  # noqa: F401 - schemas is a fixture

CHILD = Path(__file__).with_name("budget_child.py")

# Draw batches in the window's own pass, in one frame. Measured on Qt 6.10 to 6.12 (the same on each): 72 to
# 146 on the Overview, Updates and the module pages, 140 on the launch, and 75 to 107 on All settings, which
# makes only the rows near the view (it drew 82 to 390 when it made every row, in view or not).
MOST_BATCHES = 175
# Extra render passes in one frame: 23 on the launch (the desktop map's glass), 15 or 16 on Fedora Glass's
# page with the demo's frost (0.4), 9 on Dash to Panel's and Tray Icons', 2 on Wheelguard's, 0 elsewhere.
MOST_PASSES = {"start": 27, "page": 19}


def _measure(schemas, tmp_path, *args):  # noqa: F811 - the fixture's value
    if shutil.which("xvfb-run") is None:
        if os.environ.get("CI"):            # CI installs it: a missing one must not pass as a skip
            pytest.fail("xvfb-run is missing (package xvfb)")
        pytest.skip("needs xvfb-run (package xvfb) to draw with OpenGL")
    env = _env(schemas, tmp_path)
    env.update(QT_QPA_PLATFORM="xcb", QSG_RHI_BACKEND="opengl", QSG_RENDERER_DEBUG="render")
    log = tmp_path / "app.log"
    out = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1920x1200x24", "dbus-run-session", "--",
                          "sh", "-c", 'exec "$0" -I "$1" "$3" 2>"$2"', sys.executable, str(CHILD), str(log), *args],
                         env=env, capture_output=True, text=True, timeout=180)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{log.read_text() if log.exists() else ''}\n{out.stderr[-3000:]}"
    r = json.loads(line[7:])
    assert "error" not in r, r
    assert r["api"] == "OpenGL", r              # drawn on the GPU path, where batches and effects are real
    assert r["problems"] == [], "\n".join(r["problems"])
    assert _noise(log.read_text()) == []
    return r


def test_scrolling_beside_a_preview_never_draws_the_preview_again(schemas, tmp_path):  # noqa: F811 - the fixture above
    r = _measure(schemas, tmp_path, "wide")
    assert set(r["beside"].values()) == {True}, r["beside"]
    scrolled = {k: p for k, p in r["pages"].items() if k.startswith("scroll:")}
    assert {"scroll:dash-to-panel", "scroll:fedora-glass", "scroll:all:dash-to-panel"} <= set(scrolled), sorted(scrolled)
    again = {k: p for k, p in scrolled.items() if p["passes"]}
    assert again == {}, again                   # its layers are kept: a scrolled frame only moves things
    opened = {k: p for k, p in r["pages"].items() if k not in scrolled and k not in ("start", "warmup")}
    over = {k: p for k, p in opened.items() if p["passes"] > MOST_PASSES["page"] or p["pass_frames"] > 2}
    assert over == {}, over
    assert r["slow_to_settle"] == [], r["slow_to_settle"]


def test_every_page_keeps_to_the_render_budget(schemas, tmp_path):  # noqa: F811 - the fixture above
    r = _measure(schemas, tmp_path)
    pages = r["pages"]
    assert {"start", "overview", "updates", "fedora-glass", "all:dash-to-panel"} <= set(pages), sorted(pages)
    # The launch, the warm-up, Overview, Updates, each module and its All settings.
    assert len(pages) == 4 + 2 * 10, sorted(pages)
    # The warm-up draws the four preview stages once each, one at a time, out of sight: four frames with
    # passes, none with more than a page of its own draws when it opens.
    warm = pages.pop("warmup")
    assert 1 <= warm["pass_frames"] <= 4 and warm["passes"] <= MOST_PASSES["page"], warm
    assert warm["batches"] <= MOST_BATCHES, warm
    over = []
    for key, p in pages.items():
        if p["batches"] > MOST_BATCHES:
            over.append(f"{key}: {p['batches']} draw batches in one frame (at most {MOST_BATCHES})")
        most = MOST_PASSES["start" if key == "start" else "page"]
        if p["passes"] > most:
            over.append(f"{key}: {p['passes']} extra render passes in one frame (at most {most})")
        if p["pass_frames"] > 2:             # layers draw once when a page first shows, not on every frame
            over.append(f"{key}: extra render passes in {p['pass_frames']} of its {p['frames']} frames")
    assert over == [], "\n".join(over) + "\nall pages: " + json.dumps(pages)
    assert pages["fedora-glass"]["passes"] > 0, pages       # the count sees the glass: it measures something
    # Every page goes still once its motion ends: an idle page draws no frames.
    assert r["slow_to_settle"] == [], r["slow_to_settle"]

    # Blur only on glass. With the demo's frost the stages' glass blurs; at Elite's default it runs no blur
    # passes (they would change no pixel: test_glass.py). The desktop map's glass blurs a little even at
    # frost 0, as Fedora Glass's own glass does (4 px, palette.frost_blur).
    demo, default = r["effects_demo"], r["effects_default"]
    assert demo.get("other", [0, 0])[1] == 0 and default.get("other", [0, 0])[1] == 0, (demo, default)
    assert demo["Glass"][1] == demo["Glass"][0] >= 4, demo
    assert r["frost"] == 0 and default["Glass"] == [demo["Glass"][0], 0], default
