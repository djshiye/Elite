# SPDX-License-Identifier: Apache-2.0
"""One login of a person who removes Elite and installs it again (see run.sh). Run by upgrade-login/login.sh inside
their session; exits 1 if a check fails.

    first               the first login: Elite sets up. Then they turn Tray Icons off and change a setting
    first-then-leave    the same, and then `elite setup --leave`, as install.sh --remove does
    back                the first login after Elite was removed and installed again"""
import getpass
import json
import subprocess
import sys
import time
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

STEP = sys.argv[1]
WHO = getpass.getuser()
FOUR = {"dash-to-panel": "dash-to-panel@jderose9.github.com",
        "just-perfection": "just-perfection-desktop@just-perfection",
        "extension-list": "extension-list@tu.berry",
        "deja-window": "deja-window@mcast.gnomext.com"}
EXTENSIONS = Path.home() / ".local/share/gnome-shell/extensions"
STATE = Path.home() / ".local/state/elite/state.json"
OFF = "trayicons"
SETTING = "/org/gnome/shell/extensions/dash-to-panel/appicon-margin"
BUS = Gio.bus_get_sync(Gio.BusType.SESSION, None)
failed = 0


def check(ok, what, got=None):
    global failed
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + what + ("" if ok or got is None else f"  ({got})"), flush=True)


def ev(js):
    ok, res = BUS.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval",
                            GLib.Variant("(s)", (js,)), GLib.VariantType("(bs)"), 0, 10000, None).unpack()
    if not ok:
        raise RuntimeError(f"GNOME Shell refused: {res}")
    return json.loads(res) if res else None


def run(*argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False, stdin=subprocess.DEVNULL)


def modules():
    return {m["id"]: m for m in json.loads(run("elite", "list", "--json").stdout or "{}").get("modules") or []}


def on():
    return {mid for mid, m in modules().items() if m.get("enabled")}


def panels():
    return ev("global.dashToPanel?.panels?.length ?? 0")


def set_up_after(since: float) -> set[str]:
    """The modules set up since then. GNOME starts `elite setup` itself; its questions are answered with Install."""
    done, end = set(), time.time() + 240
    while time.time() < end and done != wanted:
        ev("(() => { const d = Main.layoutManager.modalDialogGroup.get_children()"
           ".find(c => c.constructor.name === 'InstallExtensionDialog');"
           " if (d) d._onInstallButtonPressed(); return true; })()")
        if STATE.is_file():
            records = json.loads(STATE.read_text())["set_up"]
            done = {mid for mid, r in records.items() if GLib.DateTime.new_from_iso8601(r["at"]).to_unix() >= since}
        time.sleep(0.5)
    time.sleep(3)
    return done


wanted = {m["id"] for m in json.loads(Path("/usr/share/elite/registry.json").read_text())["modules"]}
came = int(Path("/var/lib/elite/installed").stat().st_mtime) if STEP == "back" else 0
done = set_up_after(came)
check(done == wanted, "GNOME ran Elite's login setup, and it set up every module", f"missing {sorted(wanted - done)}")

if STEP == "back":
    check(on() == wanted - {OFF}, "all is on again but the one that was off", sorted(on() ^ (wanted - {OFF})))
    check(all((EXTENSIONS / u / "metadata.json").is_file() for u in FOUR.values()), "the four are there")
    check(panels() >= 1, "the taskbar is on screen")
    check(run("dconf", "read", SETTING).stdout.strip() == "7", "the person's own setting is as it was")
else:
    check(on() == wanted, "every module is on", sorted(wanted - on()))
    run("elite", "disable", OFF)
    run("dconf", "write", SETTING, "7")
    check(on() == wanted - {OFF}, "the person turns one off")

if STEP == "first-then-leave":
    res = run("elite", "setup", "--leave")
    check(res.returncode == 0, "elite setup --leave", res.stdout + res.stderr)
    print("      " + res.stdout.strip().replace("\n", "\n      "))
    time.sleep(2)
    check(on() == set(), "nothing of it is on", sorted(on()))
    left = [u for u in FOUR.values() if (EXTENSIONS / u).exists()]
    check(not left, "the four that Elite installed are gone", left)
    known = ev("Array.from(Main.extensionManager.getUuids()).filter(u => "
               "Main.extensionManager.lookup(u).state === 1)")
    check(not set(known) & set(FOUR.values()), "GNOME runs none of them", known)
    check(panels() == 0, "the taskbar is gone from the screen")
print(f"{WHO}, {STEP}: " + (f"{failed} checks failed" if failed else "all checks passed"))
sys.exit(1 if failed else 0)
