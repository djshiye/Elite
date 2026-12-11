"""The glass material (Glass.qml) at frost 0, Elite's default: it draws exactly what it drew with its blur on,
pixel for pixel, without the blur's render passes. Software rendering paid for those passes on the Fedora
Glass page's first draw. With frost, the blur is as it was."""
import json
import os
import subprocess
import sys
from pathlib import Path

CHILD = Path(__file__).with_name("glass_child.py")


def test_glass_at_frost_zero_skips_the_blur_and_looks_the_same(tmp_path):
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "QML_IMPORT_PATH")}
    env.update(QT_QPA_PLATFORM="offscreen", XDG_RUNTIME_DIR=str(runtime))
    out = subprocess.run([sys.executable, "-I", str(CHILD)], env=env, capture_output=True, text=True, timeout=120)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{out.stderr[-3000:]}"
    r = json.loads(line[7:])
    assert "error" not in r, r
    assert r["same_at_0"] == 0, r              # not one pixel changed
    assert r["same_with_frost"] == 0, r
    assert r["frost_shows"] > 1000, r          # and the scene is one where blur would show
    e = r["effects"]
    assert e["now@0"] < e["before@0"], e        # the blur's passes are gone at frost 0
    assert e["now@0.4"] == e["before@0.4"] == e["before@0"], e
    assert "QML" not in out.stderr and "Warning" not in out.stderr, out.stderr[-2000:]
