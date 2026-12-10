"""End-to-end checks of Elite's core against a real GNOME Shell. Run by session.sh inside the test session."""

import json
import os
import shutil
import subprocess
import sys
import time

REPO = os.environ["ELITE_REPO"]
WORK = os.environ["ELITE_E2E"]
sys.path.insert(0, os.path.join(REPO, "core"))
os.environ["ELITE_REGISTRY"] = os.path.join(WORK, "registry.json")

from gi.repository import Gio, GLib  # noqa: E402

from elite import registry  # noqa: E402
from elite.modules import Manager  # noqa: E402

CLASH, DOCK = "elite-clash@example.org", "ubuntu-dock@ubuntu.com"
failures = []


def check(cond, what):
    print(("PASS  " if cond else "FAIL  ") + what, flush=True)
    if not cond:
        failures.append(what)


def elite(*args):
    res = subprocess.run([sys.executable, "-m", "elite", *args], capture_output=True, text=True, check=False,
                         env=dict(os.environ, PYTHONPATH=os.path.join(REPO, "core")))
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def settle(seconds=1.0):
    ctx = GLib.MainContext.default()
    end = time.time() + seconds
    while time.time() < end:
        ctx.iteration(False)
        time.sleep(0.02)


mgr = Manager(registry.load())
sh = mgr.shell
check(sh.available(), "GNOME Shell is on the session bus")
print("GNOME Shell", sh.shell_version())

# Elite took over the person's own older copy of Elite Real before GNOME Shell started: Elite's copy runs, still on.
REAL = "elite-real@example.org"
home_copy = os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{REAL}")
with open(os.path.join(WORK, "takeover.log")) as fh:
    print("takeover:", fh.read().strip())
check(not os.path.lexists(home_copy), "the separate copy in the home folder was moved aside before login")
backup_dir = os.path.expanduser("~/.local/share/elite/backup")
saved = []
for stamp in sorted(os.listdir(backup_dir)) if os.path.isdir(backup_dir) else []:
    try:
        with open(os.path.join(backup_dir, stamp, REAL, "metadata.json")) as fh:
            saved.append(json.load(fh).get("version-name"))
    except (OSError, ValueError):
        saved.append(None)
check(saved == ["0.9"], f"it is in Elite's backup folder ({saved})")
info = sh.info(REAL)
check(info.get("type") == 1 and info.get("version-name") == "1.0" and info.get("path", "").startswith("/usr/share/"),
      f"GNOME Shell loaded Elite's copy, not the separate one ({info.get('path')})")
check(info.get("state") == 1 and mgr.status("real").state == "active" and not mgr.status("real").shadowed,
      "and it is on, as the separate copy was")
code, out, _ = elite("takeover", "--check")
check(code == 0 and out == "No separate copies of Elite's extensions in your home folder.", "nothing left to take over")
code, out, _ = elite("takeover", "--list", "--json")
check(code == 0 and json.loads(out)["real"][0]["version"] == "0.9", "Elite records what it took over")
# The glass login screen reminder is for the switch on Arch only: there is no pacman here.
code, out, _ = elite("login-glass", "--json")
check(code == 0 and out == "null", "no glass login screen reminder without pacman")

# Before Elite: the person has a clashing extension and Ubuntu's dock on.
subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", f"['{CLASH}', '{DOCK}']"], check=True)
settle()
check(sh.info(CLASH).get("state") == 1 and sh.info(DOCK).get("state") == 1, "clashing extension and dock start on")

events = []
handles = mgr.watch(events.append)
code, out, err = elite("enable", "real")
settle(2)
mgr.unwatch(handles)
check(code == 0, f"elite enable real: {out!r}")
check("Turned off Elite Clash, which Elite Real replaces." in out, "enable says what it turned off")
check(mgr.status("real").state == "active", "real is active")
check(sh.info(CLASH).get("enabled") is False and sh.info(DOCK).get("enabled") is False,
      "the clashing extension and the dock were turned off")
check("real" in events, "watch() reported the change")

s = Gio.Settings.new("org.gnome.shell.extensions.elite-real")
check(s.get_int("panel-size") == 48, "Elite's default (schema override) is in effect")
s.set_int("panel-size", 99)
Gio.Settings.sync()
code, out, _ = elite("reset", "real", "--yes")
check(code == 0 and Gio.Settings.new("org.gnome.shell.extensions.elite-real").get_int("panel-size") == 48,
      "elite reset goes back to Elite's default")

elite("enable", "broken")
settle()
st = mgr.status("broken")
check(st.state == "error" and "broken on purpose" in (st.error or ""), f"a failing module shows its error ({st.error})")
check(mgr.status("old").state == "out-of-date", "a module for an old GNOME shows out of date")

late = "/usr/share/gnome-shell/extensions/elite-late@example.org"
shutil.copy(os.path.join(WORK, "late-metadata.json"), os.path.join(late, "metadata.json"))
shutil.copy(os.path.join(WORK, "late-extension.js"), os.path.join(late, "extension.js"))
code, out, _ = elite("enable", "late", "--json")
res = json.loads(out)["results"][0]
check(res["needs_relogin"] and res["messages"] == ["Elite Late starts the next time you log in."],
      "an extension installed after login waits for the next login")
check(mgr.status("late").state == "waiting-for-login", "its state is waiting-for-login")

code, out, err = elite("settings", "real")
settle(3)
procs = subprocess.run(["pgrep", "-af", "org.gnome.Shell.Extensions"], capture_output=True, text=True, check=False)
check(code == 0 and "org.gnome.Shell.Extensions" in procs.stdout, f"elite settings opens the preferences window {err}")

code, out, _ = elite("status", "--json")
codes = {i["code"] for i in json.loads(out)["issues"]}
check(code == 1 and {"error", "out-of-date", "relogin"} <= codes,
      f"elite status reports the problems ({sorted(codes)})")

code, out, _ = elite("disable", "real")
settle()
check("Turned Elite Clash back on." in out and "Turned Ubuntu Dock back on." in out, "disable says what it restored")
check(sh.info(CLASH).get("enabled") is True and sh.info(DOCK).get("enabled") is True,
      "the clashing extension and the dock are back on")

# Elite Real is off now (just turned off above): first-login setup keeps it the way the person had it.
code, out, _ = elite("setup", "--json")
msgs = [msg for m in json.loads(out)["modules"] for msg in m["messages"]]
check(code == 0 and mgr.status("real").state == "inactive" and "Elite Real stays off, as you had it." in msgs,
      "elite setup keeps a module off that the person had off")
code, out, _ = elite("setup", "--force", "--json")
check(code == 0 and mgr.status("real").state == "active", "elite setup --force turns on the default modules")
code, out, _ = elite("setup")
check(out == "Elite is already set up.", "a second setup does nothing")
code, out, _ = elite("setup", "--undo")
check(mgr.status("real").state == "inactive" and sh.info(CLASH).get("enabled") is True,
      "setup --undo turns modules off and restores what they replaced")

print(elite("list")[1])
print("ALL PASS" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
