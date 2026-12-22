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
    "soundmix/extension/soundmix@djshiye.github.io/schemas/org.gnome.shell.extensions.soundmix.gschema.xml",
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
           if k not in ("DISPLAY", "WAYLAND_DISPLAY", "ELITE_DEBUG", "QML_IMPORT_PATH")}
    runtime = tmp_path / "run"          # containers have none, and Qt warns without one
    runtime.mkdir(mode=0o700, exist_ok=True)
    env.update(ELITE_DEMO="1", ELITE_TEST_HOOKS="1", QT_QPA_PLATFORM="offscreen", GSETTINGS_SCHEMA_DIR=str(schemas),
               ELITE_SCHEMA_DIR=str(schemas), XDG_STATE_HOME=str(tmp_path / "state"),
               XDG_CACHE_HOME=str(tmp_path / "cache"), XDG_RUNTIME_DIR=str(runtime), **extra)
    return env


def _noise(stderr: str) -> list[str]:
    """stderr lines that aren't the test bus's own chatter."""
    return [ln for ln in stderr.splitlines() if ln.strip() and not ln.startswith("dbus-daemon[")]


def test_every_page_and_editor_shows_without_a_warning_or_a_dead_button(schemas, tmp_path):
    # The app's own output only: services the bus starts for it (accessibility, portals) print to
    # the bus's output, which isn't the app's to answer for.
    log = tmp_path / "app.log"
    out = subprocess.run(["dbus-run-session", "--", "sh", "-c", 'exec "$0" -I "$1" 2>"$2"',
                          sys.executable, str(CHILD), str(log)], env=_env(schemas, tmp_path),
                         capture_output=True, text=True, timeout=180)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{log.read_text() if log.exists() else ''}\n{out.stderr[-3000:]}"
    res = json.loads(line[7:])
    assert res["started"], res["messages"]
    assert res["messages"] == [], "\n".join(res["messages"])
    assert _noise(log.read_text()) == []
    assert len(res["modules"]) == 10
    shown = {tuple(s["step"]): s["shown"] for s in res["seen"]}
    for mid in res["modules"]:
        assert shown[("page", mid)] == mid
        assert shown[("page", "all:" + mid)] == "all:" + mid
    assert shown[("search", "panel")] == "search"
    # Overview, Updates, search and every module's page are kept; of the All settings pages (the
    # heaviest by far), only the one opened last.
    assert res["pagesMade"] == 3 + len(res["modules"]) + 1
    # Every button on every page, sheet and editor does something when pressed.
    assert res["dead"] == [], "\n".join(f"{d['where']}: {d['type']} {d['objectName']!r} {d['name']!r}"
                                         for d in res["dead"])
    # The editor of every structured setting opens (Dash to Panel's animations, Spawn's lists, ...),
    # and each of Dash to Panel's three right-click menus has one.
    assert len(res["editors"]) >= 20 and all(e["opened"] >= 1 for e in res["editors"]), res["editors"]
    menus = {e["key"] for e in res["editors"] if e["module"] == "dash-to-panel"}
    assert {"context-menu-entries", "panel-context-menu", "show-apps-button-context-menu"} <= menus, menus
    # The main menu's sheets: keyboard shortcuts and About.
    assert res["popups"]["overlay shortcuts"] >= 1 and res["popups"]["overlay about"] >= 1, res["popups"]
    # A menu through the Store as its editor saves it: one setting, its two lists written together,
    # blank rows left out and names trimmed; reset puts both lists back.
    st = res["store"]
    assert "errors" not in st, st
    assert st["kind"] == "menu" and st["jsonKind"] == "menu" and st["pairShownOnce"], st
    assert st["set"] == "" and st["after"] == [["Files", "nautilus"], ["Terminal", "TERMINALSETTINGS"]], st
    assert st["commands"] == ["nautilus", "TERMINALSETTINGS"] and st["titles"] == ["Files", "Terminal"], st
    assert st["changed"] and st["listed"] and st["summary"] == "Files and Terminal", st
    assert st["reset"] == "" and st["afterReset"] == st["before"] and not st["changedAfterReset"], st
    assert st["json"] == "" and st["jsonValue"] == [["Disks", "gnome-disks"]], st
    assert json.loads(st["jsonStored"]) == [{"title": "Disks", "cmd": "gnome-disks"}] and st["jsonReset"] == "", st
    assert st["hasSh"] is True and st["hasNone"] is False, st
    assert st["licence"] == ["Apache License 2.0", True], st
    assert st["links"] == ["https://github.com/djshiye/Elite", "https://github.com/djshiye/Elite/issues"], st
    assert st["reordered"] == ["Same 2 items, new order", "the same 2 items, in another order"], st
    # Sliders and steppers follow one rule (Store.controlDescription): a screen reader already reads
    # the bare number and the unit from the name, so the value in words is added only when it says
    # more ("Automatic", or a value set elsewhere past the slider's end), then Elite's default only
    # when the value is not at it (review 12-11: "Default. Elite default Default").
    assert st["controls"] == {"slider-at-default": "Automatic", "slider-changed": "Elite default: Automatic",
                              "slider-beyond-the-end": "14 px. Elite default: Automatic",
                              "stepper-at-default": "Automatic", "stepper-changed": "Elite default: Automatic",
                              "stepper-number-at-default": ""}, st
    # Enter on a part of the overview's map opens its module, and focus follows to the page's title
    # with its ring (review round 3: it stayed on the hidden overview).
    (enter,) = [f for f in res["focus"] if f["case"] == "map-enter"]
    assert enter.get("shown") in res["modules"], enter
    assert enter["focus"] == "pageHeading" and enter["visible"] and enter["ring"], enter
    # Home and End in the sidebar after a row was clicked: the page, the list's row and focus agree.
    (home,) = [f for f in res["focus"] if f["case"] == "sidebar-home"]
    assert home["shown"] == home["row"] == home["focus"] == "overview", home
    (end,) = [f for f in res["focus"] if f["case"] == "sidebar-end"]
    assert end["shown"] == end["row"] == end["focus"] and end["shown"] in res["modules"], end


def test_with_a_screen_reader_pages_are_still_made_in_the_background(schemas, tmp_path):
    """With accessibility on, the pages are made in the background after start, as without: a page made
    when first opened kept Orca silent for a second or more on each first visit (review, 12-11)."""
    log = tmp_path / "app.log"
    out = subprocess.run(["dbus-run-session", "--", "sh", "-c", 'exec "$0" -I "$1" --screen-reader 2>"$2"',
                          sys.executable, str(CHILD), str(log)], env=_env(schemas, tmp_path),
                         capture_output=True, text=True, timeout=120)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{log.read_text() if log.exists() else ''}\n{out.stderr[-3000:]}"
    res = json.loads(line[7:])
    assert res["started"] and res["messages"] == [], res
    assert res["background"] is True and res["afterStart"] == 3 + len(res["modules"]), res
    assert res["shown"] == "spawn" and res["afterOpening"] == res["afterStart"], res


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


@pytest.mark.parametrize("asked", ["change", "switch"])
def test_what_was_asked_right_before_quitting_is_still_done(schemas, tmp_path, asked):
    """Fedora Glass's command, and the switch that has to come after it. Nobody sees Elite wait for that: its window
    is gone, and its name on the bus is free, so that opening Elite again opens it."""
    log, ran = tmp_path / "app.log", tmp_path / "ran"
    out = subprocess.run(["dbus-run-session", "--", "sh", "-c", 'exec "$0" -I "$1" "$2" "$3" 2>"$4"', sys.executable,
                          str(CHILD.with_name("closing_child.py")), asked, str(ran), str(log)],
                         env=_env(schemas, tmp_path), capture_output=True, text=True, timeout=60)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{log.read_text() if log.exists() else ''}\n{out.stderr[-3000:]}"
    res = json.loads(line[7:])
    assert res["rc"] == 0 and not any(res["said"]) and _noise(log.read_text()) == [], (res, log.read_text())
    assert res["open"] == {"window": True, "name": True, "command": asked == "switch", "on": asked == "change"}, res
    assert res["closing"] == {"window": False, "name": False, "command": True, "on": asked == "change"}, res
    assert res["left"] is (asked == "change") and ran.read_text() == "ran\n" and res["took"] < 5, res


SESSION_CONF = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <include>/usr/share/dbus-1/session.conf</include>
  <servicedir>{services}</servicedir>
</busconfig>
"""


@pytest.mark.skipif(not Path("/usr/share/dbus-1/session.conf").is_file() or shutil.which("gdbus") is None,
                    reason="needs the system's D-Bus session config and gdbus")
def test_a_notification_click_starts_the_app_on_its_page(schemas, tmp_path):
    """What GNOME Shell does when Elite isn't running and its notification is clicked: call the
    app's show-page action on the bus, which starts the app through its D-Bus service file."""
    state = tmp_path / "state.jsonl"
    services = tmp_path / "services"
    services.mkdir()
    (services / "io.github.djshiye.Elite.Demo.service").write_text(
        "[D-BUS Service]\nName=io.github.djshiye.Elite.Demo\n"
        f"Exec={sys.executable} -I {APP / 'elite-app'} --gapplication-service --quit-after=15000 --state={state}\n")
    conf = tmp_path / "session.conf"
    conf.write_text(SESSION_CONF.format(services=services))
    call = ("gdbus call --session --dest io.github.djshiye.Elite.Demo --object-path /io/github/djshiye/Elite/Demo "
            "--method org.freedesktop.Application.ActivateAction")
    script = f"""
set -u
{call} show-page "[<'takeover'>]" "{{}}" >/dev/null || exit 3
for i in $(seq 1 100); do grep -q '"overlay": "takeover"' "{state}" 2>/dev/null && break; sleep 0.1; done
{call} quit "[]" "{{}}" >/dev/null || exit 4
for i in $(seq 1 100); do
    gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.NameHasOwner io.github.djshiye.Elite.Demo | grep -q true || exit 0
    sleep 0.1
done
exit 5
"""
    out = subprocess.run(["dbus-run-session", f"--config-file={conf}", "--", "bash", "-c", script],
                         env=_env(schemas, tmp_path), capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, f"rc {out.returncode}\n{out.stdout}\n{out.stderr[-3000:]}"
    recs = [json.loads(ln) for ln in state.read_text().splitlines()]
    assert any(r["app"]["overlay"] == "takeover" and r["app"]["page"] == "overview" for r in recs)


def test_launcher_runs_python_isolated():
    # -I: no PYTHONPATH, user site-packages or current folder. -B: the package ships the compiled
    # Python, and nothing run as root ever writes more beside it, so removing it leaves nothing behind.
    first = (APP / "elite-app").read_text(encoding="utf-8").splitlines()[0]
    assert first == "#!/usr/bin/python3 -IB"
