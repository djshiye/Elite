# SPDX-License-Identifier: Apache-2.0
"""After an upgrade and a login: every module is there, the taskbar is on screen, and the person's own
settings and choices are kept. Run by login.sh inside the person's session; exits 1 if a check fails."""
import ast
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

WHO = sys.argv[1]
LAST = "0.9.4"                            # the last Elite with the four extensions that Everbar took over from
BEFORE = WHO.endswith("-first")          # a login under the Elite before the switch to Everbar
HAD_COPIES = WHO in ("own", "lost")
ASKED = WHO.endswith("-ask") or WHO == "keep"      # they still have the four, and Elite's app asks whether to switch
OWN_SETTINGS = HAD_COPIES or WHO in ("recent", "switched", "off")
OFF = {"everbar"} if WHO == "off" or ASKED else set()
PARTS_OFF = {"window-memory"} if WHO in ("own", "recent", "switched") else set()    # they had Deja Window off
if ASKED:
    sys.path.insert(0, "/usr/share/elite/lib")
    import elite.modules
    import elite.succession
EVERBAR = "everbar@djshiye.github.io"
# What Elite had until 0.9, and Everbar does now.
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


def strings(key):
    return set(ast.literal_eval(re.sub("^@as ", "", dconf(key) or "[]")))


def modules():
    out = subprocess.run(["elite", "list", "--json"], capture_output=True, text=True, timeout=60, check=False).stdout
    return {m["id"]: m for m in json.loads(out or "{}").get("modules") or []}


def running(uuid):
    return ev(f"Main.extensionManager.lookup('{uuid}')?.state ?? null") == 1


def offer():
    """Elite's question to this person, as its app reads it."""
    return next((m.offer for m in elite.modules.Manager().statuses() if m.id == "everbar"), None)


wanted = {m["id"] for m in json.loads(Path("/usr/share/elite/registry.json").read_text())["modules"]}
check(len(wanted) == (10 if BEFORE else 7), "Elite lists its modules", sorted(wanted))

# GNOME starts `elite setup` from the autostart entry. Its questions are answered as a person would.
asked, set_up, end = 0, set(), time.time() + 240
if ASKED:
    wanted.discard("everbar")             # it waits for the answer
while time.time() < end and not wanted <= set_up:
    if ev("(() => { const d = Main.layoutManager.modalDialogGroup.get_children()"
          ".find(c => c.constructor.name === 'InstallExtensionDialog');"
          " if (!d) return false; d._onInstallButtonPressed(); return true; })()"):
        asked += 1
    if STATE.is_file():
        set_up = set(json.loads(STATE.read_text())["set_up"])      # (the four's records stay there)
    time.sleep(0.5)
check(wanted <= set_up, "GNOME ran Elite's login setup, and it set up every module",
      f"missing {sorted(wanted - set_up)}")
check(asked == (4 if BEFORE else 0), "GNOME asked only for what was not there yet", asked)
time.sleep(5)

for mid, uuid in FOUR.items():
    state = ev(f"Main.extensionManager.lookup('{uuid}')?.state ?? null")
    if BEFORE or ASKED:
        there = (EXTENSIONS / uuid / "metadata.json").is_file()
    if ASKED:
        check(there and (state == 1) == (mid != "deja-window"), f"{mid} is as this person had it", state)
    elif BEFORE:
        check((EXTENSIONS / uuid / "metadata.json").is_file() and state == 1, f"{mid} is installed and running", state)
    else:
        check(state != 1 and not (EXTENSIONS / uuid).exists(), f"{mid} is gone from GNOME", state)
    if HAD_COPIES:
        kept = list((Path.home() / ".local/share/elite").glob(f"**/{uuid}/their-own-copy"))
        check(len(kept) == 1, f"what Elite 0.1 took over of {mid} is still in Elite's backup folder", kept)
if WHO in ("recent", "switched", "off"):  # what the switch itself moved aside: deleted once Everbar runs
    BACKUP = Path.home() / ".local/share/elite/backup"

    def saved():
        return sorted(uuid for uuid in FOUR.values() if any(BACKUP.glob(f"*/{uuid}")))
    want, end = sorted(FOUR.values()) if OFF else [], time.time() + 30
    while saved() != want and time.time() < end:
        time.sleep(1)
    check(saved() == want, "the four are " + ("saved, as Everbar isn't in use" if OFF else "deleted for good"), saved())
if not BEFORE:
    state = ev(f"Main.extensionManager.lookup('{EVERBAR}')?.state ?? null")
    expected = "off until they say yes" if ASKED else "off, as all four were" if OFF else "running"
    check((state == 1) == ("everbar" not in OFF), f"Everbar is {expected}", state)


def not_running():
    now = modules()
    return {mid: {k: now.get(mid, {}).get(k) for k in ("enabled", "state", "error")} for mid in sorted(wanted - OFF)
            if not now.get(mid, {}).get("enabled") or now[mid].get("error")
            or now[mid].get("state") in ("error", "unknown")}


wrong, end = not_running(), time.time() + 60          # the background services start a little after the login
while wrong and time.time() < end:
    time.sleep(1)
    wrong = not_running()
check(not wrong, "every module that should be on is on, none in error", wrong)
panels = ev("global.dashToPanel?.panels?.length ?? 0")
check((panels >= 1) == (WHO != "off"), "the taskbar is " + ("off" if WHO == "off" else "on screen"), panels)
if not BEFORE and not OFF:
    off = strings("/org/gnome/shell/extensions/everbar/parts-off")
    old = {"bar", "desktop-tweaks", "window-memory", "extension-menu"}
    check(off & old == PARTS_OFF, "a part of Everbar is off where its extension was off, and no other", sorted(off))
if OWN_SETTINGS:
    # Everbar reads the old extensions' settings when it first starts. If they were off, they stay where they were.
    places = (("dash-to-panel/appicon-margin", "just-perfection/dash-icon-size") if OFF
              else ("everbar/appicon-margin", "everbar/desktop-tweaks/dash-icon-size"))
    got = [dconf(f"/org/gnome/shell/extensions/{place}") for place in places]
    check(got == ["7", "32"], "the person's own settings came along", got)
# The login step kept the person's settings as they were before GNOME loaded anything new: once for each version of
# Elite. (A build that still has the last release's number brings no second one to who that release set up.)
version = subprocess.run(["elite", "version", "--json"], capture_output=True, text=True, check=True).stdout
kept_here = 2 if (ASKED or WHO in ("recent", "off")) and json.loads(version)["elite_version"] != LAST else 1
points = sorted((Path.home() / ".local/state/elite/restore-points").glob("point-*.elite"))
right = points if WHO == "switched" else len(points) == kept_here      # (1.0.0 may have kept one more)
check(bool(right), "the login kept a restore point", [p.name for p in points])
if ASKED:
    want = {"names": ["Dash to Panel", "Just Perfection", "Extension List"], "answer": "no" if WHO == "keep" else ""}
    got = offer()
    check(got is not None and sorted(got["names"]) == sorted(want["names"]) and got["answer"] == want["answer"],
          "Elite " + ("kept their no" if WHO == "keep" else "asks whether Everbar may take over"), got)
if WHO == "keep-ask":                     # "Keep what I have"
    elite.succession.decline(manager := elite.modules.Manager(), manager.module("everbar"))
if WHO == "recent-ask":                   # "Switch to Everbar": at once, in this session
    subprocess.run(["elite", "enable", "everbar"], check=True, timeout=60)
    time.sleep(5)
    check(running(EVERBAR), "a yes starts Everbar at once")
    left = [mid for mid, uuid in FOUR.items() if running(uuid)]
    check(not left, "and turns the four off", left)
    panels = ev("Main.extensionManager.lookup('everbar@djshiye.github.io') && global.dashToPanel?.panels?.length || 0")
    check(panels >= 1, "the taskbar is on screen", panels)
    got = [dconf(f"/org/gnome/shell/extensions/everbar/{key}")
           for key in ("appicon-margin", "desktop-tweaks/dash-icon-size")]
    check(got == ["7", "32"], "with the person's own settings", got)
    check(offer() is None, "and Elite asks no more", offer())
if WHO in ("recent-first", "keep-first", "off-first"):  # what this person changes before the next version comes
    for mid in FOUR if WHO == "off-first" else ("deja-window",):
        subprocess.run(["elite", "disable", mid], check=True, timeout=60)
    for key, value in (("dash-to-panel/appicon-margin", "7"), ("just-perfection/dash-icon-size", "32")):
        subprocess.run(["dconf", "write", f"/org/gnome/shell/extensions/{key}", value], check=True)
print(f"{WHO}: " + (f"{failed} checks failed" if failed else "all checks passed"))
sys.exit(1 if failed else 0)
