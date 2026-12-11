"""The glass material (Glass.qml) at frost 0, Elite's default: it draws exactly what it drew with its blur on,
pixel for pixel, without the blur's render passes. Software rendering paid for those passes on the Fedora
Glass page's first draw. With frost, the blur is as it was.

Drawn with OpenGL (Mesa's software rasterizer, in an X window under Xvfb): Qt Quick's own software
renderer draws no shader effects at all, so a comparison made with it would prove nothing. Qt's offscreen
platform forced onto OpenGL is no substitute: on Qt 6.12 it drew the same scene differently run to run."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

CHILD = Path(__file__).with_name("glass_child.py")


def test_glass_at_frost_zero_skips_the_blur_and_looks_the_same(tmp_path):
    if shutil.which("xvfb-run") is None:
        if os.environ.get("CI"):            # CI installs it: a missing one must not pass as a skip
            pytest.fail("xvfb-run is missing (package xvfb)")
        pytest.skip("needs xvfb-run (package xvfb) to draw with OpenGL")
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "QML_IMPORT_PATH")}
    env.update(QT_QPA_PLATFORM="xcb", QSG_RHI_BACKEND="opengl", XDG_RUNTIME_DIR=str(runtime),
               XDG_CACHE_HOME=str(tmp_path / "cache"))
    out = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1280x800x24", sys.executable, "-I", str(CHILD)],
                         env=env, capture_output=True, text=True, timeout=120)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{out.stderr[-3000:]}"
    r = json.loads(line[7:])
    assert "error" not in r, r
    assert r["api"] == ["OpenGL"], r            # drawn on the GPU path, where the effects really run
    assert r["blur_shows"] > 1000, r            # the blur draws in this setup: the comparison means something
    assert r["same_at_0"] == 0, r               # not one pixel changed at frost 0
    assert r["same_with_frost"] == 0, r
    e = r["effects"]
    assert e["now@0"] < e["before@0"], e         # the blur's passes are gone at frost 0
    assert e["now@0.4"] == e["before@0.4"] == e["before@0"], e
    assert "QML" not in out.stderr and "Warning" not in out.stderr, out.stderr[-2000:]
