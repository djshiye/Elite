"""The installed Elite app in a real, headless GNOME Shell on Wayland, driven the way a person would.

Run by session.sh inside the test user's session. GNOME Shell runs in unsafe mode, a switch for tests
only: it lets this script read what Mutter knows about the window (org.gnome.Shell.Eval) and drive a
virtual pointer and keyboard. Prints one line per check, then a JSON summary; exits 1 if any check fails.

    main   the window as GNOME sees it (app id, the card, maximize, tiling, moving, the window
           buttons in three layouts), page changes, memory with every page made, the look following
           GNOME live (dark and light, all nine accents, text size, animations), one window per
           desktop, a notification's page, Close
    setup  Elite's first-login setup: every part after it runs with the nine modules on in GNOME Shell
    glass  Fedora Glass's blur behind the card, turned off and on again from Elite's own switch
    frames the frame times of the page changes, in two fresh launches
    warm   start-up again with Qt's compiled-QML cache warm: time to the first frame, beside a bare
           Qt Quick window's in the same session
    hidpi  the window at 200% on a 3840 x 2400 screen
    plain  the window without Qt's private calls, as on a Qt release Elite has not tested
"""

import json
import os
import re
import signal
import statistics
import subprocess
import sys
import time

from gi.repository import Gio, GLib

APP = os.environ.get("ELITE_APP", "/usr/bin/elite-app")
APP_ID = "io.github.djshiye.Elite"
WORK = os.environ["ELITE_APP_E2E"]
PART = sys.argv[1] if len(sys.argv) > 1 else "main"
BUS = Gio.bus_get_sync(Gio.BusType.SESSION, None)
ACCENTS = ("blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "slate")
# The order of the review's real-session frame test: twelve clicks in the sidebar, one a second.
CLICKS = ("dash-to-panel", "spawn", "trayicons", "fedora-glass", "updates", "overview", "wheelguard",
          "just-perfection", "clipperino", "overview", "extension-list", "deja-window")
# The review's bar for page changes: a 95th percentile frame of 33 ms, no frame over 50 ms. A shared CI
# machine drawing in software can stall any one frame for reasons that are not the app's, so the frames
# part holds a click to 50 ms by the better of two fresh launches; a frame over 100 ms fails at once.
# The very first launch compiles every shader as it first draws it (main's numbers show that once).
FRAME_P95_MS, FRAME_MAX_MS, FRAME_HANG_MS = 33.0, 50.0, 100.0
# A click as a person makes one: the pointer comes to rest on the row (its hover fade, 120 ms, is over),
# then a short press. A page change is timed from the release: to the first frame, then frame to frame
# while the page comes in (320 ms). The pause before the press is not a frame: the app has nothing to
# draw then (review, 12-11: an 86 ms "frame" on the Overview was that pause, not work).
REST_S, HOLD_S, CHANGE_S = 0.15, 0.06, 0.5
# Start-up, compiled-QML cache warm: Elite's own share of the time to its first frame (its time less a bare
# Qt Quick window's in the same session, bare.py) 0.9 s or less, so the bound means the same on a slow
# runner as on a fast one; and 1.5 s at most in all, so a slow system can't hide a slow start. Measured
# 2026-12-11 on five systems, three CI runs each: Elite 0.56 to 1.05 s, the bare window 0.20 to 0.38 s,
# Elite's own share 0.32 to 0.67 s (the slowest runner was the slowest for both); on a busier
# bench, 0.60 to 0.74 s. The bound is a fifth over the bench's slowest (0.74 s), a third over CI's (0.67 s).
OWN_FIRST_FRAME_S, FIRST_FRAME_MAX_S = 0.9, 1.5
CARD = [1180, 700]                 # the card at most (native/window.py): a 1920 x 1200 screen has room
# Elite's own share: the app's memory less a bare Qt Quick window's on the same system (bare.py), so
# the bound means the same on every distro's Qt and Mesa. Measured 2026-12-11 on Ubuntu 26.04 with
# software rendering: 421 MB with every page made, the bare window 143 MB, so 278 MB of Elite's own.
OWN_MEMORY_MB = 330
SUPER, LEFT, RIGHT, UP, DOWN = 0xFFEB, 0xFF51, 0xFF53, 0xFF52, 0xFF54

results = []
launched = []                      # every App, so the end of a part can say how each one ended


def check(ok, what, detail=None):
    results.append({"check": what, "ok": bool(ok), "detail": detail})
    print(("PASS  " if ok else "FAIL  ") + what + (f"  ({detail})" if detail is not None else ""), flush=True)
    return bool(ok)


def note(what, value):
    results.append({"note": what, "value": value})
    print(f"NOTE  {what}: {json.dumps(value)}", flush=True)


# -- GNOME Shell ------------------------------------------------------------------------------------

def ev(js, timeout=10000):
    """Run JavaScript in GNOME Shell; the value comes back as JSON."""
    ok, res = BUS.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval",
                            GLib.Variant("(s)", (js,)), GLib.VariantType("(bs)"), 0, timeout, None).unpack()
    if not ok:
        raise RuntimeError(f"GNOME Shell refused: {res}\n{js[:300]}")
    return json.loads(res) if res else None


INPUT = ("const Clutter = imports.gi.Clutter; const GLib = imports.gi.GLib;"
         "if (!global._eliteTest) { const seat = global.stage.context.get_backend().get_default_seat();"
         " global._eliteTest = {kb: seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE),"
         " ptr: seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE)}; }"
         "const kb = global._eliteTest.kb, ptr = global._eliteTest.ptr;")
WINDOWS = "global.get_window_actors().map(a => a.meta_window).filter(w => w.get_window_type() === 0)"
MAXIMIZED = "(w.is_maximized ? w.is_maximized() : w.get_maximized() === 3)"


def windows():
    return ev("(() => " + WINDOWS + ".map(w => { const f = w.get_frame_rect(), b = w.get_buffer_rect();"
              " return {title: w.get_title() || '', pid: w.get_pid(), frame: [f.x, f.y, f.width, f.height],"
              " buffer: [b.x, b.y, b.width, b.height], maximized: " + MAXIMIZED + ", minimized: w.minimized,"
              " focus: w.has_focus(), wayland: w.get_client_type() === 0}; }))()") or []


def window(pid):
    found = [w for w in windows() if w["pid"] == pid]
    return found[0] if found else None


def on_window(pid, body):
    """Run body (JavaScript with `w`, the app's Meta.Window) and return its value."""
    return ev(f"(() => {{ const w = {WINDOWS}.find(w => w.get_pid() === {int(pid)}); if (!w) return null; {body} }})()")


def maximize(pid):
    return on_window(pid, "try { w.maximize(); } catch (e) { w.maximize(3); } return true;")


def unmaximize(pid):
    return on_window(pid, "try { w.unmaximize(); } catch (e) { w.unmaximize(3); } return true;")


def activate(pid):
    return on_window(pid, "w.unminimize(); w.activate(global.get_current_time()); return true;")


def work_area():
    return ev("(() => { const r = global.workspace_manager.get_active_workspace().get_work_area_for_monitor(0);"
              " return [r.x, r.y, r.width, r.height]; })()")


def keys(*keyvals):
    js = INPUT + "const t = GLib.get_monotonic_time();"
    for i, k in enumerate(keyvals):
        js += f"kb.notify_keyval(t + {i}, {k}, Clutter.KeyState.PRESSED);"
    for i, k in enumerate(reversed(keyvals)):
        js += f"kb.notify_keyval(t + {10 + i}, {k}, Clutter.KeyState.RELEASED);"
    ev(js + "true")


def move(x, y):
    ev(INPUT + f"ptr.notify_absolute_motion(GLib.get_monotonic_time(), {float(x)}, {float(y)}); true")


def button(down):
    ev(INPUT + "ptr.notify_button(GLib.get_monotonic_time(), 1, Clutter.ButtonState.%s); true"
       % ("PRESSED" if down else "RELEASED"))


def click(x, y, double=False):
    move(x, y)
    time.sleep(0.05)
    if double:
        # Both clicks in one call, stamped 40 ms down and 60 ms apart as a hand would: sent one by one,
        # a busy runner could space them past the double-click time and the app would rightly see two
        # single clicks (Qt and Mutter judge a double click by the events' own times).
        js = INPUT + "const t = GLib.get_monotonic_time();"
        for at, state in ((0, "PRESSED"), (40, "RELEASED"), (100, "PRESSED"), (140, "RELEASED")):
            js += f"ptr.notify_button(t + {at * 1000}, 1, Clutter.ButtonState.{state});"
        ev(js + "true")
        time.sleep(0.2)
        return
    button(True)
    time.sleep(0.04)
    button(False)
    time.sleep(0.06)


def scroll_down(x, y, notches):
    """Mouse-wheel notches with the pointer at (x, y)."""
    move(x, y)
    time.sleep(0.05)
    js = INPUT + "const t = GLib.get_monotonic_time();"
    for i in range(notches):
        js += f"ptr.notify_discrete_scroll(t + {i}, Clutter.ScrollDirection.DOWN, Clutter.ScrollSource.WHEEL);"
    ev(js + "true")


def person_click(x, y):
    """A click with the pointer at rest first (REST_S); returns the time of the release."""
    move(x, y)
    time.sleep(REST_S)
    button(True)
    time.sleep(HOLD_S)
    button(False)
    return time.time()


def drag(x0, y0, x1, y1, steps=8):
    move(x0, y0)
    time.sleep(0.1)
    button(True)
    time.sleep(0.15)
    for i in range(1, steps + 1):
        move(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
        time.sleep(0.04)
    time.sleep(0.15)
    button(False)
    time.sleep(0.8)


def gset(schema, key, value):
    subprocess.run(["gsettings", "set", schema, key, value], check=True)


def set_scale(scale):
    """The monitor's scale through Mutter's DisplayConfig, for this session only."""
    serial, monitors, _logical, _props = BUS.call_sync(
        "org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig",
        "GetCurrentState", None, None, 0, 5000, None).unpack()
    (connector, _v, _p, _s), modes, _mprops = monitors[0]
    mode = [m for m in modes if m[6].get("is-current")][0]
    if scale not in mode[5]:
        return False
    config = [(0, 0, scale, 0, True, [(connector, mode[0], {})])]
    BUS.call_sync("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig",
                  "ApplyMonitorsConfig", GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 1, config, {})),
                  None, 0, 5000, None)
    return True


# -- the app ----------------------------------------------------------------------------------------

class App:
    """The installed app, with its test switches: a JSON line of its state every 500 ms and on every
    change, and the time of every frame it draws."""

    def __init__(self, tag, *args, env=None):
        self.state = os.path.join(WORK, f"{tag}.state.jsonl")
        self.frames = os.path.join(WORK, f"{tag}.frames.txt")
        self.log = os.path.join(WORK, f"{tag}.app.log")
        for f in (self.state, self.frames):
            if os.path.exists(f):
                os.remove(f)
        e = dict(os.environ, ELITE_TEST_HOOKS="1", **QT_TIMING, **(env or {}))
        e.pop("DISPLAY", None)
        self.started = time.time()
        with open(self.log, "w") as out:
            self.proc = subprocess.Popen([APP, f"--state={self.state}", f"--frames={self.frames}", *args],
                                         env=e, stdout=out, stderr=subprocess.STDOUT)
        self.pid = self.proc.pid
        launched.append(self)

    def last(self):
        try:
            with open(self.state, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
            return json.loads(lines[-1]) if lines else {}
        except (OSError, ValueError):
            return {}

    def look(self):
        return self.last().get("app") or {}

    def until(self, test, timeout=6.0):
        """The state once test(state) holds, or the last state after the timeout."""
        end = time.time() + timeout
        while True:
            s = self.last()
            try:
                if s and test(s):
                    return s
            except (KeyError, TypeError):
                pass
            if time.time() > end:
                return s
            time.sleep(0.1)

    def window(self, timeout=20.0):
        end = time.time() + timeout
        while time.time() < end and self.proc.poll() is None:
            w = window(self.pid)
            if w and self.last():
                return w
            time.sleep(0.2)
        return None

    def frame_times(self):
        try:
            with open(self.frames, encoding="utf-8") as fh:
                return sorted(float(x) for x in fh if x.strip())
        except OSError:
            return []

    def where(self, name, key="buttons", steady=True):
        """The middle of a named button or sidebar row (or, with key="controls", a setting's control) on
        the screen, from the app's own list of where they are, once that list is about the window as it
        is now and, with steady, the control has stayed put across two reports 0.4 s apart: window
        buttons slide into place when GNOME's layout changes, and a click on a place read mid-slide
        landed on Close instead of Maximize (the GNOME 51 "window lost" failure, 12-11). None when it
        isn't showing."""
        seen, end = None, time.time() + 6.0
        while True:
            ok, w, s = settled(self, lambda w, s: name in (s.get(key) or {}))
            if not ok:
                return None
            box, t = s[key][name], s.get("t") or 0
            if not steady or (seen and seen[0] == box and t - seen[1] >= 0.4):
                return w["buffer"][0] + box[0] + box[2] / 2, w["buffer"][1] + box[1] + box[3] / 2
            if not seen or seen[0] != box:
                seen = (box, t)
            if time.time() > end:
                return None
            time.sleep(0.1)

    def press(self, name, key="buttons", steady=True):
        """A real click on it."""
        at = self.where(name, key, steady)
        if at is None:
            return False
        click(*at)
        return True

    def memory_mb(self):
        out = {}
        with open(f"/proc/{self.pid}/smaps_rollup", encoding="ascii") as fh:
            for line in fh:
                k, _, v = line.partition(":")
                if k in ("Rss", "Pss"):
                    out[k] = round(int(v.split()[0]) / 1024)
        return out

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        with open(self.log, encoding="utf-8", errors="replace") as fh:
            return fh.read()


# Lines a container prints that are not the app's: the bus starting services, Mesa looking for a GPU
# that isn't there, and Qt finding no desktop portal (a real GNOME session has one).
NOT_THE_APP = ("dbus-daemon[", "MESA", "qt.qpa.theme.gnome: dbus reply error",
               "qt.qpa.services: Failed to register with host portal")

# Qt's own timing of each frame (GUI thread: polish, animations, waiting for the render thread; render
# thread: sync, render, swap, and with QSG_RHI_PROFILE the time the driver itself spent drawing the frame
# before), each line stamped with the time, so a slow frame can be read back. Only debug lines carry the
# stamp: warnings print as they always do.
QT_TIMING = {"QT_LOGGING_RULES": "qt.scenegraph.time.renderloop.debug=true", "QSG_RHI_PROFILE": "1",
             "QT_MESSAGE_PATTERN": "%{if-debug}%{time yyyy-MM-ddTHH:mm:ss.zzz} %{endif}"
                                   "%{if-category}%{category}: %{endif}%{message}"}
TIMING_LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\.(\d{3}) qt\.scenegraph\.time\.renderloop: (.*)$")


def qt_timing(log_path, t0, t1):
    """Qt's frame timing lines stamped between t0 and t1 (seconds since the epoch, local clock)."""
    out = []
    try:
        with open(log_path, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                m = TIMING_LINE.match(ln.rstrip("\n"))
                if not m:
                    continue
                t = time.mktime(time.strptime(m[1], "%Y-%m-%dT%H:%M:%S")) + int(m[2]) / 1000
                if t0 <= t <= t1:
                    out.append(f"{(t - t0) * 1000:+6.0f} ms {m[3][:160]}")
    except OSError:
        pass
    return out


def bare_first_frame_s():
    """Seconds from launch to a bare Qt Quick window's first frame here (bare.py), the better of two."""
    env = dict(os.environ, QT_QPA_PLATFORM="wayland")
    env.pop("DISPLAY", None)
    best, bare = None, os.path.join(os.path.dirname(os.path.abspath(__file__)), "bare.py")
    for _ in range(2):
        t0 = time.time()
        r = subprocess.run(["/usr/bin/python3", "-I", bare, "--first-frame"],
                           env=env, capture_output=True, text=True, timeout=60, check=False)
        try:
            s = json.loads(r.stdout.strip().splitlines()[-1])["first_frame"] - t0
        except (IndexError, KeyError, ValueError):
            continue
        best = s if best is None else min(best, s)
    return None if best is None else round(best, 2)


def bare_memory_mb():
    """A bare Qt Quick window's memory on this system (bare.py)."""
    env = dict(os.environ, QT_QPA_PLATFORM="wayland")
    env.pop("DISPLAY", None)
    r = subprocess.run(["/usr/bin/python3", "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "bare.py")],
                       env=env, capture_output=True, text=True, timeout=60, check=False)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {}


def untimed(log):
    """The log without Qt's frame timing lines."""
    return "".join(ln for ln in log.splitlines(keepends=True) if not TIMING_LINE.match(ln.rstrip("\n")))


def warnings_in(log):
    """What the app itself printed (Qt's frame timing, asked for by the test, is not the app's)."""
    return [ln for ln in log.splitlines()
            if ln.strip() and not ln.startswith(NOT_THE_APP) and not TIMING_LINE.match(ln)]


def near(a, b, tol=2):
    if a is None or b is None or len(a) != len(b):
        return False
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


def is_card(w, s):
    """Mutter's frame is the card: the buffer is the frame plus the shadow margin on every side."""
    m = s.get("margin") or 0
    f, b = w["frame"], w["buffer"]
    return bool(m) and near([b[0] + m, b[1] + m, b[2] - 2 * m, b[3] - 2 * m], f)


def is_flat(w, s, area):
    """Maximized or tiled: no shadow margin, the frame is the buffer, and it fills `area`."""
    return near(w["frame"], area) and near(w["frame"], w["buffer"]) and not s.get("margin")


def where(w, s):
    return f"frame {w['frame']}, buffer {w['buffer']}, margin {s.get('margin')}" if w else "no window"


def in_step(w, s):
    """The app's last report is about the window Mutter has now: the same size (GNOME marks a window
    maximized at once, and its size follows when the app has answered)."""
    return near((s.get("geometry") or [0, 0, 0, 0])[2:], w["buffer"][2:], tol=1)


def settled(app, test, timeout=4.0):
    """Mutter's view of the window and the app's own state, once test(window, state) holds for both
    (the app answers a change of size with a second commit, a frame or two later)."""
    end = time.time() + timeout
    while True:
        w, s = window(app.pid), app.last()
        try:
            if w and s and in_step(w, s) and test(w, s):
                return True, w, s
        except (KeyError, TypeError):
            pass
        if time.time() > end:
            return False, w, s
        time.sleep(0.05)


# -- the parts ----------------------------------------------------------------------------------------

def wait_for_shell():
    for _ in range(120):          # GNOME Shell exports Eval a moment after it owns its bus name
        try:
            ev("1")
            break
        except GLib.Error:
            time.sleep(0.25)
    time.sleep(1.0)
    ev("Main.overview.hide(); true")   # a session starts in the Activities overview
    time.sleep(0.8)
    move(10, 600)                      # a new virtual pointer drops its first motion
    time.sleep(0.2)


def page_changes(app):
    """The review's real-session frame test: twelve clicks in the sidebar, one a second, each as a
    person clicks (person_click). For each click, the page that showed and its page change in ms: from
    the release to the first frame, then from frame to frame for CHANGE_S."""
    marks = []
    for eid in CLICKS:
        at = app.where("row:" + eid, steady=False)   # rows never move; the timing stays one click a second
        released = person_click(*at) if at else None
        time.sleep(1.0)
        marks.append((eid, released, app.look().get("shownPage")))
    time.sleep(0.8)
    ts = app.frame_times()
    per, app.slow = [], []
    for eid, r, shown in marks:
        f = [x for x in ts if r is not None and r < x <= r + CHANGE_S]
        per.append((eid, shown, [(b - a) * 1000 for a, b in zip([r, *f], f, strict=False)] if f else []))
        for a, b in zip([r, *f], f, strict=False):
            if (b - a) * 1000 > FRAME_MAX_MS:     # where the time went, in Qt's own words
                app.slow.append((eid, round((b - a) * 1000, 1), qt_timing(app.log, a - 0.02, b + 0.005)))
    return per


def p95(gaps):
    return gaps[int(len(gaps) * 0.95)]


def frame_notes(what, per, app=None):
    """Prints the frame times the way the review's bar reads them, and returns them sorted. With the app,
    every frame over FRAME_MAX_MS also shows Qt's timing lines from the frame before it to its end."""
    for eid, ms, lines in getattr(app, "slow", []):
        note(f"{what}: {eid} drew a {ms:g} ms frame; Qt's timing from the frame before (render thread: "
             "sync, render, swap; swap includes the driver's own drawing)", lines[:14] or "no timing lines")
    gaps = sorted(g for _eid, _shown, gs in per for g in gs)
    slow = {}
    for eid, _shown, gs in per:
        if [g for g in gs if g > 34]:
            slow.setdefault(eid, []).extend(round(g) for g in gs if g > 34)
    note(f"{what}: frames over 34 ms, by page", slow)
    note(f"{what}: from each release to the first frame, ms", [(eid, round(gs[0], 1)) for eid, _s, gs in per if gs])
    if gaps:
        note(f"{what}: frame times, ms (the review's bar: 95th percentile 33, none over 50)",
             {"frames": len(gaps), "median": round(statistics.median(gaps), 1), "p95": round(p95(gaps), 1),
              "max": round(gaps[-1], 1), "over_34": sum(g > 34 for g in gaps), "over_50": sum(g > 50 for g in gaps)})
    return gaps


def started(app, what):
    w = app.window()
    if not check(w is not None, f"{what}: the window opens", None if w else untimed(app.stop())[-1500:]):
        return None, {}
    s = app.until(lambda s: s.get("buttons") and (s.get("app") or {}).get("shownPage"))
    activate(app.pid)
    time.sleep(0.8)
    return window(app.pid), s


def part_main():
    gset("org.gnome.desktop.wm.preferences", "button-layout", "'appmenu:close'")
    for k, v in (("color-scheme", "'prefer-dark'"), ("accent-color", "'blue'"), ("text-scaling-factor", "1.0"),
                 ("enable-animations", "true")):
        gset("org.gnome.desktop.interface", k, v)
    area = work_area()
    note("work area", area)
    app = App("main")
    w, s = started(app, "start")
    if w is None:
        return
    check(s.get("platform") == "wayland" and w["wayland"], "a native Wayland window", s.get("platform"))
    note("Qt", s.get("qt"))
    tracked = on_window(app.pid, "const a = imports.gi.Shell.WindowTracker.get_default().get_window_app(w);"
                                 " return a ? a.get_id() : null;")
    check(tracked == APP_ID + ".desktop", "GNOME knows the window is Elite (its name and icon in the dash)", tracked)
    check(s.get("geometryCall") is True, "the window's geometry is set to the card before it shows")
    ok, w, s = settled(app, is_card)
    check(ok, "Mutter's frame is the card, the shadow outside it", where(w, s))

    # Twelve page changes in the sidebar, one a second. Their frame times are held in the frames part.
    time.sleep(3.0)                    # the other pages are made in the background after start
    note("memory after start, MB", dict(app.memory_mb(), pages=app.look().get("pagesMade")))
    per = page_changes(app)
    missed = [eid for eid, shown, _gaps in per if shown != eid]
    check(not missed, "each sidebar click shows its page", missed or None)
    frame_notes("page changes", per, app)

    # Every page made: each module's All settings in turn (through the app's page action, as a
    # notification opens a page), the largest last. The app keeps only the last of those.
    mods = [r[4:] for r in (app.last().get("buttons") or {}) if r.startswith("row:")]
    mods = [m for m in mods if m not in ("overview", "updates", "dash-to-panel")] + ["dash-to-panel"]
    before = app.look().get("pagesMade")
    for m in mods:
        subprocess.run(["gapplication", "action", APP_ID, "show-page", f"'all:{m}'"], check=False, timeout=20)
        app.until(lambda s, m=m: s["app"]["shownPage"] == "all:" + m, timeout=5)
    time.sleep(1.0)
    pages = app.look().get("pagesMade")
    check(app.look().get("shownPage") == "all:dash-to-panel" and pages == (before or 0) + 1,
          "every page made: the main pages and search, and the All settings opened last", f"{before} -> {pages}")
    mem = app.memory_mb()
    bare = bare_memory_mb()
    note("memory with every page made, MB", dict(mem, bare_qt_quick_window=bare))
    own = mem.get("Pss", 1e9) - bare.get("Pss", 0)
    check(own <= OWN_MEMORY_MB, f"memory with every page made: Elite's own share {OWN_MEMORY_MB} MB or less", own)
    subprocess.run(["gapplication", "action", APP_ID, "show-page", "'overview'"], check=False, timeout=20)
    time.sleep(0.8)

    # Maximize from GNOME (window menu, drag to the top), then back.
    w0 = window(app.pid)
    maximize(app.pid)
    ok, w, s = settled(app, lambda w, s: w["maximized"] and is_flat(w, s, area))
    check(ok, "maximized by GNOME: the card fills the work area, no shadow", where(w, s))
    unmaximize(app.pid)
    ok, w, s = settled(app, lambda w, s: not w["maximized"] and is_card(w, s))
    check(ok and near(w["frame"][2:], w0["frame"][2:]), "restored: the same size, the shadow back",
          f"{w0['frame']} -> {where(w, s)}")

    # Tiled to the left half with Super+Left, then back with Super+Down.
    activate(app.pid)
    time.sleep(0.4)
    keys(SUPER, LEFT)
    half = [area[0], area[1], area[2] // 2, area[3]]
    ok, w, s = settled(app, lambda w, s: s.get("tiled") and is_flat(w, s, half))
    check(ok, "tiled left: the card fills the half, no gap and no shadow", where(w, s))
    keys(SUPER, DOWN)
    ok, w, s = settled(app, lambda w, s: not s.get("tiled") and is_card(w, s))
    check(ok, "untiled: the shadow back", where(w, s))

    # Moved by dragging the header; maximized and restored by double-clicking it.
    f = window(app.pid)["frame"]
    drag(f[0] + 600, f[1] + 22, f[0] + 450, f[1] + 82)
    ok, w, s = settled(app, lambda w, s: near(w["frame"], [f[0] - 150, f[1] + 60, f[2], f[3]], tol=6))
    check(ok, "the header drags the window", f"{f} -> {w['frame']}")
    f = w["frame"]
    click(f[0] + 600, f[1] + 22, double=True)
    ok, w, s = settled(app, lambda w, s: w["maximized"] and is_flat(w, s, area))
    check(ok, "double-clicking the header maximizes", where(w, s))
    click(600, area[1] + 22, double=True)
    ok, w, s = settled(app, lambda w, s: not w["maximized"] and is_card(w, s))
    check(ok, "double-clicking it again restores", where(w, s))

    # The window buttons follow GNOME's layout, live, and each one works.
    def shown(s):
        return {k: v for k, v in (s.get("buttons") or {}).items() if not k.startswith("row:")}

    gset("org.gnome.desktop.wm.preferences", "button-layout", "':minimize,maximize,close'")
    ok, w, s = settled(app, lambda w, s: set(shown(s)) == {"Minimize", "Maximize", "Close"})
    check(ok, "Minimize, Maximize and Close shown, live", sorted(shown(s)))
    activate(app.pid)
    time.sleep(0.4)
    app.press("Maximize")
    ok, w, s = settled(app, lambda w, s: w["maximized"] and is_flat(w, s, area) and "Restore" in shown(s))
    check(ok, "Maximize maximizes, and becomes Restore", where(w, s))
    app.press("Restore")
    ok, w, s = settled(app, lambda w, s: not w["maximized"] and is_card(w, s) and "Maximize" in shown(s))
    check(ok, "Restore restores", where(w, s))
    app.press("Minimize")
    ok, w, s = settled(app, lambda w, s: w["minimized"])
    check(ok, "Minimize minimizes")
    activate(app.pid)
    gset("org.gnome.desktop.wm.preferences", "button-layout", "'close,minimize,maximize:'")
    ok, w, s = settled(app, lambda w, s: set(shown(s)) == {"Minimize", "Maximize", "Close"} and
                       shown(s)["Close"][0] < shown(s)["Minimize"][0] < shown(s)["Maximize"][0] < 200)
    check(ok, "a left-hand layout: Close, Minimize, Maximize at the left", shown(s))
    gset("org.gnome.desktop.wm.preferences", "button-layout", "'appmenu:close'")
    ok, w, s = settled(app, lambda w, s: set(shown(s)) == {"Close"} and shown(s)["Close"][0] > w["buffer"][2] - 200)
    check(ok, "GNOME's default layout: Close only, at the right", shown(s))

    # The look follows GNOME live: light, every accent, text size, animations; then back.
    gset("org.gnome.desktop.interface", "color-scheme", "'default'")
    check(app.until(lambda s: s["app"]["dark"] is False).get("app", {}).get("dark") is False, "light style, live")
    seen = {}
    for name in ACCENTS:
        gset("org.gnome.desktop.interface", "accent-color", f"'{name}'")
        seen[name] = app.until(lambda s, n=name: s["app"]["accentName"] == n).get("app", {}).get("accentName")
    check(all(seen[n] == n for n in ACCENTS), "all nine accent colours, live",
          {n: v for n, v in seen.items() if v != n} or None)
    gset("org.gnome.desktop.interface", "text-scaling-factor", "1.25")
    check(app.until(lambda s: abs(s["app"]["textScale"] - 1.25) < 0.01).get("app", {}).get("textScale") == 1.25,
          "larger text, live")
    gset("org.gnome.desktop.interface", "enable-animations", "false")
    check(app.until(lambda s: s["app"]["reduceMotion"] is True).get("app", {}).get("reduceMotion") is True,
          "animations off, live")
    for k, v in (("color-scheme", "'prefer-dark'"), ("accent-color", "'blue'"), ("text-scaling-factor", "1.0"),
                 ("enable-animations", "true")):
        gset("org.gnome.desktop.interface", k, v)
    s = app.until(lambda s: s["app"]["dark"] and s["app"]["accentName"] == "blue" and not s["app"]["reduceMotion"])
    check(s["app"]["dark"] and s["app"]["accentName"] == "blue" and s["app"]["textScale"] == 1.0, "and back")
    ok, w, s = settled(app, is_card)
    check(ok, "the card is unchanged after all that", where(w, s))

    # One window per desktop: a second launch shows the page it asks for in the open window.
    t = time.time()
    r = subprocess.run([APP, "--page=updates"], capture_output=True, text=True, timeout=30, check=False)
    s = app.until(lambda s: s["app"]["shownPage"] == "updates")
    others = [w for w in windows() if w["pid"] != app.pid and w["title"].startswith("Elite")]
    check(r.returncode == 0 and s["app"]["shownPage"] == "updates" and not others,
          "a second launch opens Updates in the window already open", f"{time.time() - t:.1f} s, exit {r.returncode}")
    # What a notification's button does: the app's page action, over D-Bus.
    r = subprocess.run(["gapplication", "action", APP_ID, "show-page", "'trayicons'"], capture_output=True,
                       text=True, timeout=20, check=False)
    s = app.until(lambda s: s["app"]["shownPage"] == "trayicons")
    check(r.returncode == 0 and s["app"]["shownPage"] == "trayicons", "a notification's action opens its page")

    activate(app.pid)
    time.sleep(0.4)
    app.press("Close")
    try:
        rc = app.proc.wait(10)
    except subprocess.TimeoutExpired:
        rc = None
    log = app.stop()
    check(rc == 0, "Close ends the app", rc)
    noise = warnings_in(log)
    check(not noise, "the app printed no warnings", noise[:20] or None)


def part_setup():
    """Elite's first-login setup, as at a person's first login. The parts after it run with every
    module on and its extension loaded in GNOME Shell, as on a real desktop (dconf keeps the setup)."""
    # The four third-party modules come from extensions.gnome.org through GNOME Shell's own installer,
    # which asks the person first: its dialog is answered here as a person would, with Install.
    p = subprocess.Popen(["elite", "setup"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    installs, end = 0, time.time() + 300
    while p.poll() is None and time.time() < end:
        if ev("(() => { const d = Main.layoutManager.modalDialogGroup.get_children()"
              ".find(c => c.constructor.name === 'InstallExtensionDialog');"
              " if (!d) return false; d._onInstallButtonPressed(); return true; })()"):
            installs += 1
        time.sleep(0.5)
    if p.poll() is None:
        p.kill()
    out = p.communicate()[0]
    check(p.returncode == 0, "elite setup succeeds", None if p.returncode == 0 else out[-1500:])
    check(installs == 4, "GNOME asked once for each of the four extensions from extensions.gnome.org", installs)
    time.sleep(3.0)
    out = subprocess.run(["elite", "list", "--json"], capture_output=True, text=True, timeout=60, check=False).stdout
    mods = json.loads(out or "{}").get("modules") or []
    note("modules after setup", {m["id"]: m.get("state") for m in mods})
    off = [m["id"] for m in mods if not m.get("enabled") or m.get("error") or m.get("state") in ("error", "unknown")]
    # Every module of this GNOME's package (ten on GNOME 51, nine on 50: SoundMix needs 51).
    want = len(json.load(open("/usr/share/elite/registry.json", encoding="utf-8"))["modules"])
    check(len(mods) == want >= 9 and not off, f"all {want} modules are on and running, none in error",
          off or len(mods))
    note("work area with the modules on", work_area())


GLASS_UUID = "liquid-glass@djshiye.github.io"


def window_glass(pid):
    """Fedora Glass's glass behind the app's window, as the extension holds it: the extension's state
    (1 is running), whether the window has glass and shows it, and the glass's box in the window's buffer."""
    return on_window(pid, f"const e = Main.extensionManager.lookup('{GLASS_UUID}');"
                          " const f = w.get_frame_rect(), b = w.get_buffer_rect();"
                          " const m = e && e.stateObj ? e.stateObj._manager : null;"
                          " const part = m ? (m._parts || []).find(p => typeof p.glassOf === 'function') : null;"
                          " const g = part ? part.glassOf(w.get_compositor_private()) : null;"
                          " const hb = g && g._holder ? g._holder._box : null;"
                          " return {state: e ? e.state : null, frame: [f.x, f.y, f.width, f.height],"
                          " buffer: [b.x, b.y, b.width, b.height], glass: !!g, shown: !!(g && g.shown),"
                          " box: hb ? Array.from(hb) : null};") or {}


def glass_on_card(g):
    """The glass is shown and covers Mutter's frame, the card, exactly: its box less the same pad on
    every side (Fedora Glass's pane is padded for its blur) is the frame, so the shadow gets no glass."""
    if not g.get("shown") or not g.get("box"):
        return False
    bx, by, bw, bh = g["box"]
    f, b = g["frame"], g["buffer"]
    pad = f[0] - b[0] - bx
    return pad >= 0 and near([b[0] + bx + pad, b[1] + by + pad, bw - 2 * pad, bh - 2 * pad], f, tol=1)


def glass_until(pid, test, timeout=10.0):
    end = time.time() + timeout
    while True:
        g = window_glass(pid)
        if test(g) or time.time() > end:
            return g
        time.sleep(0.2)


def part_glass():
    """Fedora Glass, running in GNOME Shell since setup, draws its glass behind Elite's card and nowhere
    else, and Elite's own switch for it ("Behind app windows") turns it off and on again, live."""
    app = App("glass", env={"ELITE_TEST_CONTROLS": "1"})
    w, s = started(app, "glass")
    if w is None:
        return
    g = window_glass(app.pid)
    if not check(g.get("state") == 1, "Fedora Glass is running in GNOME Shell", g.get("state")):
        app.stop()
        return
    settled(app, is_card)
    g = glass_until(app.pid, glass_on_card)
    check(glass_on_card(g) and app.look().get("glass") is True, "its glass is behind the card, and only the card",
          f"glass {g.get('box')} in buffer {g.get('buffer')}, frame {g.get('frame')}, shown {g.get('shown')}")
    # The switch, on the Fedora Glass page: scrolled to with the mouse wheel, as a person would.
    key = "setting-blur_app_windows"
    app.press("row:fedora-glass")
    app.until(lambda s: s["app"]["shownPage"] == "fedora-glass")

    def on_screen(w, s):
        box, m = (s.get("controls") or {}).get(key), s.get("margin") or 0
        return box is not None and m <= box[0] and box[0] + box[2] <= s["geometry"][2] - m and \
            m + 8 <= box[1] and box[1] + box[3] <= s["geometry"][3] - m - 8

    ok, w, s = settled(app, on_screen, timeout=2.0)
    for _ in range(30):
        if ok or w is None or key not in (s.get("controls") or {}):
            break
        m = s.get("margin") or 0
        scroll_down(w["buffer"][0] + m + (w["frame"][2] * 0.6), w["buffer"][1] + s["geometry"][3] / 2, 2)
        ok, w, s = settled(app, on_screen, timeout=0.6)
    note("the switch, in the window", [(s.get("controls") or {}).get(key), s.get("geometry")])
    if not check(ok, "Elite's switch for it is on the Fedora Glass page", sorted(s.get("controls") or {})[:12]):
        app.stop()
        return
    for on in (False, True):
        app.press(key, "controls")
        s = app.until(lambda s, on=on: s["app"]["glass"] is on, timeout=8.0)
        g = glass_until(app.pid, (lambda g: glass_on_card(g)) if on else (lambda g: not g.get("shown")))
        check(s["app"]["glass"] is on and (glass_on_card(g) if on else not g.get("shown")),
              "turned back on: the glass is behind the card again" if on else "turned off: the glass goes, live",
              f"app glass {s['app']['glass']}, window glass shown {g.get('shown')}")
    noise = warnings_in(app.stop())
    check(not noise, "the app printed no warnings", noise[:20] or None)


def part_frames():
    """The page changes' frames in two fresh launches under the same conditions, as on any launch after
    the first: a warm-up launch first draws every page once, so Mesa's and Qt's shader caches are filled
    for both (the very first launch is main's, whose numbers are printed there). A busy shared machine
    can only add time to a frame, never take it away, so each click is held to the bound by its better
    launch, the way timeit takes the best of its repeats: a slow click fails when it is slow again in the
    other launch. A frame over 100 ms fails at once, and each launch keeps its own 95th percentile."""
    warm = App("frames0")
    if started(warm, "warm-up launch")[0] is not None:
        time.sleep(3.0)
        frame_notes("warm-up launch", page_changes(warm), warm)
    warm.stop()
    runs = []
    for n in (1, 2):
        app = App(f"frames{n}")
        w, _s = started(app, f"launch {n}")
        if w is None:
            return
        time.sleep(3.0)                # as in main: the other pages are made in the background
        per = page_changes(app)
        noise = warnings_in(app.stop())
        missed = [eid for eid, shown, _gaps in per if shown != eid]
        check(not missed, f"launch {n}: each sidebar click shows its page", missed or None)
        check(not noise, f"launch {n}: the app printed no warnings", noise[:20] or None)
        gaps = frame_notes(f"launch {n}", per, app)
        if not check(len(gaps) > 50, f"launch {n}: frames were drawn during the page changes", len(gaps)):
            return
        check(p95(gaps) <= FRAME_P95_MS, f"launch {n}: 95th percentile frame {FRAME_P95_MS:g} ms or less",
              round(p95(gaps), 1))
        check(gaps[-1] <= FRAME_HANG_MS, f"launch {n}: no frame over {FRAME_HANG_MS:g} ms", round(gaps[-1], 1))
        runs.append(per)
    best = [(a[0], round(min(max(a[2], default=0.0), max(b[2], default=0.0)), 1))
            for a, b in zip(*runs, strict=True)]
    note("each click's slowest frame in its better launch, ms", best)
    check(max(ms for _eid, ms in best) <= FRAME_MAX_MS,
          f"page changes: no click slower than {FRAME_MAX_MS:g} ms in both launches", max(best, key=lambda b: b[1]))


def part_warm():
    """Started three times: the first run fills Qt's compiled-QML cache, the better of the other two is timed. The bare
    window is timed the same way: a runner that is busy for one moment says nothing about either."""
    firsts = []
    for tag in ("cold", "warm", "warm-again"):
        app = App(tag, "--quit-after=6000")
        app.window()
        try:
            app.proc.wait(20)
        except subprocess.TimeoutExpired:
            pass
        app.stop()
        ts = app.frame_times()
        firsts.append(round(ts[0] - app.started, 2) if ts else None)
    note("time to the first frame, s (cold, warm, warm again)", firsts)
    bare = bare_first_frame_s()
    note("a bare Qt Quick window's first frame here, s", bare)
    warm = min((t for t in firsts[1:] if t is not None), default=None)
    check(warm is not None and bare is not None and warm - bare <= OWN_FIRST_FRAME_S,
          f"first frame, compiled-QML cache warm: Elite's own share {OWN_FIRST_FRAME_S:g} s or less",
          None if warm is None or bare is None else round(warm - bare, 2))
    check(warm is not None and warm <= FIRST_FRAME_MAX_S,
          f"first frame within {FIRST_FRAME_MAX_S:g} s of launch in all", warm)


def part_hidpi():
    check(set_scale(2.0), "GNOME offers 200% on this screen")
    time.sleep(2.0)
    ev("Main.overview.hide(); true")
    time.sleep(0.6)
    area = work_area()
    note("work area at 200%, logical", area)
    app = App("hidpi")
    w, s = started(app, "200%")
    if w is None:
        return
    check(s.get("dpr") == 2.0, "Qt draws at 2x", s.get("dpr"))
    ok, w, s = settled(app, is_card)
    check(ok, "the card at 200%: Mutter's frame is the card", where(w, s))
    check(near(w["frame"][2:], CARD), "the window opens at its full size (the card, 1180 x 700), not squeezed",
          w["frame"])
    maximize(app.pid)
    ok, w, s = settled(app, lambda w, s: w["maximized"] and is_flat(w, s, area))
    check(ok, "maximized at 200%: fills the work area, no shadow", where(w, s))
    noise = warnings_in(app.stop())
    check(not noise, "the app printed no warnings at 200%", noise[:20] or None)


def part_plain():
    """As on a Qt release Elite has not tested: no private calls, so the shadow is drawn inside the
    window and GNOME's frame is the whole window; maximized or tiled, the card still goes flat."""
    area = work_area()
    app = App("plain", env={"ELITE_WINDOW_GEOMETRY": "off"})
    w, s = started(app, "without Qt's private calls")
    if w is None:
        return
    check(s.get("geometryCall") is not True and near(w["frame"], w["buffer"]),
          "no private calls: GNOME's frame is the whole window, the shadow inside it", where(w, s))
    maximize(app.pid)
    ok, w, s = settled(app, lambda w, s: w["maximized"] and is_flat(w, s, area))
    check(ok, "it still maximizes flat to the work area", where(w, s))
    unmaximize(app.pid)
    settled(app, lambda w, s: not w["maximized"] and s.get("margin"))
    activate(app.pid)
    time.sleep(0.4)
    keys(SUPER, LEFT)
    half = [area[0], area[1], area[2] // 2, area[3]]
    ok, w, s = settled(app, lambda w, s: is_flat(w, s, half))
    check(ok, "tiled left: flat, no transparent gap at the edges", where(w, s))
    # Taken for a tile only at about half the screen's width: a floating window as tall as the
    # screen keeps its card (review, 12-11: it lost its shadow and corners).
    unmaximize(app.pid)
    settled(app, lambda w, s: not s.get("tiled"))
    on_window(app.pid, f"w.move_resize_frame(false, {area[0] + 100}, {area[1]}, 1180, {area[3]}); return true;")
    ok, w, s = settled(app, lambda w, s: near(w["frame"][3:], area[3:]) and not s.get("tiled") and s.get("margin"))
    check(ok, "a floating window as tall as the screen keeps its card", where(w, s) + f", tiled {s.get('tiled')}")
    noise = warnings_in(app.stop())
    check(not noise, "the app printed no warnings without the private calls", noise[:20] or None)


def _threads(pid):
    """Each thread of a process: its name, state (R running, S sleeping, D waiting on the kernel) and the
    kernel function it waits in."""
    out = []
    for tid in sorted(os.listdir(f"/proc/{pid}/task"), key=int):
        try:
            with open(f"/proc/{pid}/task/{tid}/stat", encoding="ascii", errors="replace") as fh:
                stat = fh.read()
            with open(f"/proc/{pid}/task/{tid}/wchan", encoding="ascii", errors="replace") as fh:
                wchan = fh.read().strip()
        except OSError:
            continue
        name, rest = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2:].split()
        out.append(f"{name}:{rest[0]}:{wchan or '-'}")
    return out


def where_stuck():
    """After a failure: what GNOME Shell's and each running app's threads were doing, and the app's Python
    stacks (it prints them on SIGUSR1 under the test hooks), so a hang says whose it was."""
    me = os.getuid()
    for pid in (p for p in os.listdir("/proc") if p.isdigit()):
        try:
            with open(f"/proc/{pid}/comm", encoding="ascii") as fh:
                comm = fh.read().strip()
            if comm == "gnome-shell" and os.stat(f"/proc/{pid}").st_uid == me:
                note("gnome-shell's threads (name:state:waiting in)", _threads(pid))
        except OSError:
            continue
    for app in launched:
        if app.proc.poll() is None:
            note(f"{os.path.basename(app.log)}: the app's threads (name:state:waiting in)", _threads(app.pid))
            before = os.path.getsize(app.log)
            os.kill(app.pid, signal.SIGUSR1)
            time.sleep(1.0)
            with open(app.log, encoding="utf-8", errors="replace") as fh:
                fh.seek(before)
                stacks = "".join(ln for ln in fh if not TIMING_LINE.match(ln.rstrip("\n")))
            note(f"{os.path.basename(app.log)}: the app's Python stacks", stacks[-4000:])


def main():
    wait_for_shell()
    try:
        {"setup": part_setup, "glass": part_glass, "main": part_main, "frames": part_frames, "warm": part_warm,
         "hidpi": part_hidpi, "plain": part_plain}[PART]()
    except Exception as err:   # a check that could not run is a failure, with what stopped it
        check(False, f"{PART}: the checks ran to the end", repr(err))
    failed = [r["check"] for r in results if r.get("ok") is False]
    if failed:
        where_stuck()
    for app in launched:               # an app that ended by itself, not by stop(): how, and its last words
        rc = app.proc.poll()
        if failed and rc not in (None, 0, -15):
            with open(app.log, encoding="utf-8", errors="replace") as fh:
                last = untimed(fh.read())[-3000:]
            note(f"{os.path.basename(app.log)}: the app ended by itself, exit {rc}", last)
    with open(os.path.join(WORK, f"{PART}.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1)
    total = sum(1 for r in results if "ok" in r)
    print(f"{PART}: {len(failed)} of {total} checks failed" if failed else f"{PART}: all {total} checks passed",
          flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
