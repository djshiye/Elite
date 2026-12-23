# SPDX-License-Identifier: Apache-2.0
"""After an upgrade and a login: every module is there, the taskbar is on screen, and the person's own
settings and choices are kept. Run by login.sh inside the person's session; exits 1 if a check fails."""
import json
import subprocess
import sys
import time
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

WHO = sys.argv[1]
HAD_COPIES = WHO in ("own", "lost")
OWN_SETTINGS = HAD_COPIES or WHO == "recent"
OFF = {"deja-window"} if WHO in ("own", "recent") else set()
FOUR = {"dash-to-panel": "dash-to-panel@jderose9.github.com",
        "just-perfection": "just-perfection-desktop@just-perfection",
        "extension-list": "extension-list@tu.berry",
        "deja-window": "deja-window@mcast.gnomext.com"}
EXTENSIONS = Path.home() / ".local/share/gnome-shell/extensions"
STATE = Path.home() / ".local/state/elite/state.json"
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


def dconf(path):
    return subprocess.run(["dconf", "read", path], capture_output=True, text=True, check=True).stdout.strip()


def modules():
    out = subprocess.run(["elite", "list", "--json"], capture_output=True, text=True, timeout=60, check=False).stdout
    return {m["id"]: m for m in json.loads(out or "{}").get("modules") or []}


wanted = {m["id"] for m in json.loads(Path("/usr/share/elite/registry.json").read_text())["modules"]}
check(len(wanted) == 10, "Elite lists its ten modules", sorted(wanted))

# GNOME starts `elite setup` from the autostart entry. Its questions are answered as a person would.
asked, set_up, end = 0, set(), time.time() + 240
while time.time() < end and set_up != wanted:
    if ev("(() => { const d = Main.layoutManager.modalDialogGroup.get_children()"
          ".find(c => c.constructor.name === 'InstallExtensionDialog');"
          " if (!d) return false; d._onInstallButtonPressed(); return true; })()"):
        asked += 1
    if STATE.is_file():
        set_up = set(json.loads(STATE.read_text())["set_up"])
    time.sleep(0.5)
check(set_up == wanted, "GNOME ran Elite's login setup, and it set up every module",
      f"missing {sorted(wanted - set_up)}")
check(asked == (0 if OWN_SETTINGS else 4), "GNOME asked only for what was not there yet", asked)
time.sleep(15 if WHO == "recent" else 3)  # recent was set up before: time for a set-up that shouldn't come

mods = modules()
for mid, uuid in FOUR.items():
    check((EXTENSIONS / uuid / "metadata.json").is_file(), f"{mid} is installed")
    if HAD_COPIES:
        check((EXTENSIONS / uuid / "their-own-copy").is_file(), f"{mid} is the person's own copy")
    state = ev(f"Main.extensionManager.lookup('{uuid}')?.state ?? null")
    if mid in OFF:
        check(state != 1, f"{mid} is still off, as the person had it", state)
    else:
        check(state == 1, f"{mid} is running", state)
wrong = sorted(mid for mid in wanted - OFF
               if not mods.get(mid, {}).get("enabled") or mods[mid].get("error")
               or mods[mid].get("state") in ("error", "unknown"))
check(not wrong, "every module that should be on is on, none in error", wrong)
check(ev("global.dashToPanel?.panels?.length ?? 0") >= 1, "the taskbar is on screen")
if OWN_SETTINGS:
    margin = dconf("/org/gnome/shell/extensions/dash-to-panel/appicon-margin")
    icons = dconf("/org/gnome/shell/extensions/just-perfection/dash-icon-size")
    check((margin, icons) == ("7", "32"), "the person's own settings are kept", (margin, icons))
# The login step kept the person's settings as they were before GNOME loaded anything new: once for each version of
# Elite. (A build that still has 0.5.0's number brings no second one to the person 0.5.0 set up.)
version = subprocess.run(["elite", "version", "--json"], capture_output=True, text=True, check=True).stdout
kept_here = 2 if WHO == "recent" and json.loads(version)["elite_version"] != "0.5.0" else 1
points = sorted((Path.home() / ".local/state/elite/restore-points").glob("point-*.elite"))
check(len(points) == kept_here, "the login kept a restore point", [p.name for p in points])
if points and (HAD_COPIES or kept_here == 2):
    kept = json.loads(points[-1].read_text())["modules"]
    dtp, deja = kept.get("dash-to-panel", {}), kept.get("deja-window", {})
    got = (dtp.get("on"), dtp.get("settings", {}).get("appicon-margin"), deja.get("on"))
    check(got == (True, 7, "deja-window" not in OFF), "it holds what was on and the person's own settings", got)
if WHO == "recent-first":  # what this person changes before the next version comes
    subprocess.run(["elite", "disable", "deja-window"], check=True, timeout=60)
    for key, value in (("dash-to-panel/appicon-margin", "7"), ("just-perfection/dash-icon-size", "32")):
        subprocess.run(["dconf", "write", f"/org/gnome/shell/extensions/{key}", value], check=True)
print(f"{WHO}: " + (f"{failed} checks failed" if failed else "all checks passed"))
sys.exit(1 if failed else 0)
