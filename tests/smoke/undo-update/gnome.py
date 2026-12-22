# SPDX-License-Identifier: Apache-2.0
"""What gnome.sh checks in each of its four logins, inside the person's session, and what happens there."""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from gi.repository import Gio, GLib

LOGIN = int(sys.argv[1])
UUID = "dash-to-panel@jderose9.github.com"
DATA = Path.home() / ".local/share"
HERE, WAITING = DATA / "gnome-shell/extensions" / UUID, DATA / "gnome-shell/extension-updates" / UUID
FIRST = Path.home() / "first.json"                  # its metadata as it came
KEPT = DATA / "elite/versions" / UUID
ACTIVE, ERROR = 1, 3
SETTING = "/org/gnome/shell/extensions/dash-to-panel/appicon-margin"
BUS = Gio.bus_get_sync(Gio.BusType.SESSION, None)
failures = []


def ev(js):
    """Run JavaScript in GNOME Shell; the value comes back as JSON."""
    ok, res = BUS.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval",
                            GLib.Variant("(s)", (js,)), GLib.VariantType("(bs)"), 0, 10000, None).unpack()
    if not ok:
        raise RuntimeError(f"GNOME Shell refused: {res}")
    return json.loads(res) if res else None


def wait(what, seconds=30):
    until, seen = time.monotonic() + seconds, what()
    while not seen and time.monotonic() < until:
        time.sleep(0.25)
        seen = what()
    return seen


def check(name, ok, seen=""):
    print(f"  {'ok' if ok else 'FAILED'}  {name}" + (f"   (saw: {seen})" if not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def state():
    """The extension as GNOME Shell runs it: [state, version, error]."""
    return ev(f"(() => {{ const e = Main.extensionManager.lookup('{UUID}');"
              " return e ? [e.state, e.metadata.version, `${e.error || ''}`] : null; })()")


def notes():
    """The notifications in GNOME's list: [title, text] of each."""
    return ev("Main.messageTray.getSources().flatMap(s => s.notifications.map(n => [n.title, n.body]))")


def about():
    """Those about Dash to Panel, from Elite or from the extension itself ("Dash to Panel has been updated!")."""
    return [n for n in notes() if "Dash to Panel" in n[0]]


def meta(folder=HERE):
    return json.loads((folder / "metadata.json").read_text())


def elite(*args):
    r = subprocess.run(["/usr/bin/elite", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
    return r.returncode, r.stdout.strip() or r.stderr.strip()


def undoable():
    code, out = elite("undo", "--json")
    assert code == 0, out
    return next(u for u in json.loads(out) if u["id"] == "dash-to-panel")


def dconf(*args):
    return subprocess.run(["dconf", *args], capture_output=True, text=True, check=True).stdout.strip()


def download(number, name, *, broken=False):
    """An update as GNOME's own downloader leaves it for the next login."""
    shutil.rmtree(WAITING, ignore_errors=True)
    shutil.copytree(KEPT / str(json.loads(FIRST.read_text())["version"]), WAITING)
    (WAITING / "metadata.json").write_text(json.dumps(json.loads(FIRST.read_text())
                                                      | {"version": number, "version-name": name}))
    if broken:
        file = WAITING / "extension.js"
        code = file.read_text()
        assert code.count("enable() {") == 1, "Dash to Panel's enable() has changed: change this test"
        file.write_text(code.replace("enable() {", "enable() { throw new Error('a bad update');"))


def first():
    check("Dash to Panel runs", wait(lambda: (state() or [0])[0] == ACTIVE), state())
    FIRST.write_text(json.dumps(meta()))
    number = meta()["version"]
    check("Elite kept a copy of it", meta(KEPT / str(number)) == meta(), list(KEPT.glob("*")))
    check("there is nothing to go back to yet", undoable()["target"] == "", undoable())
    dconf("write", SETTING, "7")
    download(number + 1, "99.1", broken=True)


def second():
    number = json.loads(FIRST.read_text())["version"]
    check("GNOME put the update in place", wait(lambda: state()[1] == number + 1), state())
    check("and it fails", wait(lambda: state()[0] == ERROR), state())
    said = wait(about, 60)
    check("Elite says so, once", len(said) == 1 and said[0][0] == "Dash to Panel stopped working"
          and said[0][1].endswith("to 99.1. Click to go back to the version you had."), notes())
    u = undoable()
    check("the version before is there to go back to",
          u["recent"] and not u["password"] and u["target"] == str(number), u)
    code, out = elite("undo", "dash-to-panel")
    check("going back needs no password", code == 0 and out.endswith("Log out and back in to finish."), out)
    check("GNOME takes it for the update it already had",
          (meta()["version"], meta()["elite-version"]) == (number + 1, str(number)), meta())
    check("and what it said is taken back", wait(lambda: not about(), 5), notes())
    status = next(s for s in json.loads(elite("status", "--json")[1])["modules"] if s["id"] == "dash-to-panel")
    check("until the next login it only waits for that", status["needs_relogin"] is True, status)


def third():
    number = json.loads(FIRST.read_text())["version"]
    check("the version before runs again", wait(lambda: state()[:2] == [ACTIVE, number + 1]), state())
    check("with the setting made before", dconf("read", SETTING) == "7", dconf("read", SETTING))
    time.sleep(3)
    check("and nothing more is said", not about(), notes())
    u = undoable()
    check("Elite says what is skipped", u["skipping"] and u["skips"] == "99.1", u)
    code, out = elite("undo", "--newest", "dash-to-panel")
    check("the update can be had back", code == 0 and "elite-version" not in meta(), out)
    code, out = elite("undo", "dash-to-panel")
    check("and be undone again", code == 0 and meta()["elite-version"] == str(number), out)
    download(number + 2, "99.2")


def fourth():
    number = json.loads(FIRST.read_text())["version"]
    check("GNOME brought the next update, and it runs", wait(lambda: state()[:2] == [ACTIVE, number + 2]), state())
    u = wait(lambda: (u := undoable()) and u["installed"] == "99.2" and u)
    check("nothing is skipped any more", u and not u["skipping"], undoable())
    check("the setting is still there", dconf("read", SETTING) == "7", dconf("read", SETTING))


{1: first, 2: second, 3: third, 4: fourth}[LOGIN]()
sys.exit(1 if failures else 0)
