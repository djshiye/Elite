"""Runs WindowShell against a real headless weston and reads Qt's Wayland protocol log."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("weston") is None, reason="weston is not installed")

CHILD = Path(__file__).with_name("weston_child.py")


@pytest.fixture(scope="module")
def weston():
    runtime = tempfile.mkdtemp(prefix="elite-weston-")   # mkdtemp is 0700
    socket = "elite-" + uuid.uuid4().hex[:8]
    env = dict(os.environ, XDG_RUNTIME_DIR=runtime)
    proc = subprocess.Popen(["weston", "--backend=headless", f"--socket={socket}"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if (Path(runtime) / socket).exists():
                break
            if proc.poll() is not None:
                pytest.skip("weston did not start")
            time.sleep(0.1)
        else:
            pytest.skip("weston socket never appeared")
        yield runtime, socket
    finally:
        proc.kill()
        proc.wait()
        shutil.rmtree(runtime, ignore_errors=True)


def run_child(weston, **extra):
    runtime, socket = weston
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "ELITE_WINDOW_GEOMETRY", "XDG_SESSION_TYPE")}
    env.update(XDG_RUNTIME_DIR=runtime, WAYLAND_DISPLAY=socket, QT_QPA_PLATFORM="wayland", WAYLAND_DEBUG="1",
               QT_QUICK_BACKEND="software", **extra)
    out = subprocess.run([sys.executable, str(CHILD)], env=env, capture_output=True, text=True, timeout=60)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("STATE ")), None)
    assert line, f"no state printed (rc {out.returncode})\n{out.stderr[-3000:]}"
    return json.loads(line[6:]), out.stderr


def test_geometry_call_sets_card_geometry(weston):
    state, log = run_child(weston)
    print("RESULT", state["qt"], "geometryCall", state["geometryCall"], "tiling read", state["tilingAvailable"],
          "offset", state["offset"], "notes", state["notes"])
    assert state["platform"] == "wayland"
    assert state["geometryCall"] is True and state["marginsAvailable"] is True
    cw, ch = state["card"]
    assert re.search(rf"set_window_geometry\(20, 20, {cw}, {ch}\)", log)
    assert state["geometry"][2:] == [cw + 40, ch + 40]
    assert state["applied"] == 20
    assert state["tilingAvailable"] and state["tiling"] == 0 and state["tiled"] is False


def test_geometry_off_falls_back(weston):
    state, log = run_child(weston, ELITE_WINDOW_GEOMETRY="off")
    assert state["geometryCall"] is False and state["marginsAvailable"] is False
    assert state["applied"] is None
    assert not re.search(r"set_window_geometry\(20, 20,", log)
