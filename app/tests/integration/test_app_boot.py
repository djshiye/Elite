"""Starts the real app (demo mode: stand-in data, settings in memory) and checks that it comes up,
shows every page without a single Qt or QML warning, and keeps to one window per desktop."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2]
REPO = APP.parent
CHILD = Path(__file__).with_name("app_child.py")

pytestmark = [
    pytest.mark.skipif(shutil.which("dbus-run-session") is None, reason="dbus-run-session is not installed"),
    pytest.mark.skipif(shutil.which("glib-compile-schemas") is None, reason="glib-compile-schemas is not installed"),
    pytest.mark.skipif(not (REPO / "vendor").is_dir(), reason="the extensions' sources (vendor/) are not here"),
]

# The extensions' schemas, as GNOME Shell would have them installed.
EXTENSION_SCHEMAS = (
    "spawn/schemas/org.gnome.shell.extensions.spawn.gschema.xml",
    "dash-to-panel/schemas/org.gnome.shell.extensions.dash-to-panel.gschema.xml",
    "clipperino/extension/schemas/org.gnome.shell.extensions.clipperino.gschema.xml",
    "just-perfection/src/schemas/org.gnome.shell.extensions.just-perfection.gschema.xml",
    "deja-window/src/schemas/org.gnome.shell.extensions.deja-window.gschema.xml",
    "trayicons/trayicons@djshiye.github.io/schemas/org.gnome.shell.extensions.trayicons.gschema.xml",
)
EXTENSION_LIST = "extension-list/51/res/schema/schemas.gschema.xml.in"   # a meson template
EXTENSION_LIST_ID = "org.gnome.shell.extensions.extension-list"


@pytest.fixture(scope="module")
def schemas(tmp_path_factory):
    d = tmp_path_factory.mktemp("schemas")
    for f in (APP / "tests/fixtures/gnome-schemas").glob("*.xml"):
        shutil.copy(f, d / f.name)
    for rel in EXTENSION_SCHEMAS:
        shutil.copy(REPO / "vendor" / rel, d / Path(rel).name)
    text = (REPO / "vendor" / EXTENSION_LIST).read_text(encoding="utf-8")
    text = (text.replace("@rdnn@", EXTENSION_LIST_ID).replace("@path@", "/org/gnome/shell/extensions/extension-list/")
            .replace("@gettext@", "extension-list"))
    (d / f"{EXTENSION_LIST_ID}.gschema.xml").write_text(text, encoding="utf-8")
    subprocess.run(["glib-compile-schemas", "--strict", str(d)], check=True)
    return d


def _env(schemas, tmp_path, **extra):
    env = {k: v for k, v in os.environ.items()
           if k not in ("DISPLAY", "WAYLAND_DISPLAY", "ELITE_UI", "ELITE_DEBUG", "QML_IMPORT_PATH")}
    runtime = tmp_path / "run"          # containers have none, and Qt warns without one
    runtime.mkdir(mode=0o700, exist_ok=True)
    env.update(ELITE_DEMO="1", QT_QPA_PLATFORM="offscreen", GSETTINGS_SCHEMA_DIR=str(schemas),
               ELITE_SCHEMA_DIR=str(schemas), XDG_STATE_HOME=str(tmp_path / "state"),
               XDG_CACHE_HOME=str(tmp_path / "cache"), XDG_RUNTIME_DIR=str(runtime), **extra)
    return env


def _noise(stderr: str) -> list[str]:
    """stderr lines that aren't the test bus's own chatter."""
    return [ln for ln in stderr.splitlines() if ln.strip() and not ln.startswith("dbus-daemon[")]


def test_every_page_shows_without_a_warning(schemas, tmp_path):
    out = subprocess.run(["dbus-run-session", "--", sys.executable, "-I", str(CHILD)], env=_env(schemas, tmp_path),
                         capture_output=True, text=True, timeout=180)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{out.stderr[-3000:]}"
    res = json.loads(line[7:])
    assert res["started"], res["messages"]
    assert res["messages"] == [], "\n".join(res["messages"])
    assert _noise(out.stderr) == []
    assert len(res["modules"]) == 9
    shown = {tuple(s["step"]): s["shown"] for s in res["seen"]}
    for mid in res["modules"]:
        assert shown[("page", mid)] == mid
        assert shown[("page", "all:" + mid)] == "all:" + mid
    assert shown[("search", "panel")] == "search"
    assert res["pagesMade"] >= 2 + 2 * len(res["modules"])


def test_second_launch_hands_over_to_the_running_app(schemas, tmp_path):
    state = tmp_path / "state.jsonl"
    script = f"""
set -u
"{sys.executable}" -I "{APP / 'elite-app'}" --quit-after=8000 --state="{state}" 2>"{tmp_path / 'first.log'}" &
first=$!
for i in $(seq 1 100); do [ -s "{state}" ] && break; sleep 0.1; done
start=$(date +%s%N)
"{sys.executable}" -I "{APP / 'elite-app'}" --page=updates 2>"{tmp_path / 'second.log'}"
echo "second $? $(( ($(date +%s%N) - start) / 1000000 ))"
wait $first
echo "first $?"
"""
    out = subprocess.run(["dbus-run-session", "--", "bash", "-c", script], env=_env(schemas, tmp_path),
                         capture_output=True, text=True, timeout=120)
    second = re.search(r"^second (\d+) (\d+)$", out.stdout, re.M)
    first = re.search(r"^first (\d+)$", out.stdout, re.M)
    assert second and first, out.stdout + out.stderr
    assert second.group(1) == "0" and first.group(1) == "0"
    assert int(second.group(2)) < 3000, "a second launch should hand over at once"
    for name in ("first.log", "second.log"):
        assert _noise((tmp_path / name).read_text()) == [], name
    recs = [json.loads(ln) for ln in state.read_text().splitlines()]
    pages = [r["app"]["page"] for r in recs]
    assert pages[0] == "overview" and "updates" in pages   # one process showed both pages


def test_launcher_runs_python_isolated():
    first = (APP / "elite-app").read_text(encoding="utf-8").splitlines()[0]
    assert first == "#!/usr/bin/python3 -I"
