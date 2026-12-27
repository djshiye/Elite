"""Demo mode (``ELITE_DEMO=1``): the real UI on stand-in backends.

Used for screenshots and UI tests on machines without GNOME Shell. Nothing here touches
the real desktop: settings live in memory (``GSETTINGS_BACKEND=memory``) and the JSON
files of app modules go to a throwaway folder.
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from gi.repository import GLib, GObject

from .backends.core import in_words
from .backends.shell import Status
from .backends.updates import Report, UpdateInfo

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures"


_prepared = False


def prepare():
    """Point settings and config files at stand-ins. Call it before anything reads GSettings: the
    backend is picked once per process. Calling it again does nothing."""
    global _prepared
    if _prepared:
        return
    _prepared = True
    os.environ["GSETTINGS_BACKEND"] = "memory"
    os.environ.setdefault("ELITE_MODULES_DIR", str(FIXTURES / "modules"))
    if "XDG_CONFIG_HOME" not in os.environ or not os.environ.get("ELITE_DEMO_KEEP_CONFIG"):
        cfg = Path(tempfile.mkdtemp(prefix="elite-demo-"))
        atexit.register(shutil.rmtree, cfg, True)      # the stand-in files go when the demo does
        os.environ["XDG_CONFIG_HOME"] = str(cfg)
        (cfg / "liquid-glass").mkdir()
        (cfg / "liquid-glass/settings.json").write_text(json.dumps({"frost": 0.4, "radius": 20, "tint": "#8fa8c8"}))
        (cfg / "wheelguard").mkdir()
        (cfg / "wheelguard/config.json").write_text(json.dumps({"enabled": True, "lock_ms": 300, "scroll_speed": 120}))
        _synced_folder(cfg / "home/Nextcloud")


def _synced_folder(folder: Path):
    """The folder the demo offers for the same setup on every computer. ELITE_DEMO_SAME=1: a laptop has its setup in it."""
    from .bridge import samesetup
    folder.mkdir(parents=True)
    if os.environ.get("ELITE_DEMO_SAME") != "1":
        return
    laptop, now = "5f0c1a2b3c4d", int(time.time() * 1000)
    theirs = {("fedora-glass", "frost"): 0.55, ("fedora-glass", "radius"): 24, ("everbar", "panel-sizes"): 44,
              ("trayicons", "icon-size"): 22, ("clipperino", samesetup.ON): False}
    doc = samesetup.build(laptop, {where: samesetup.entry(now - 60_000, laptop, v) for where, v in theirs.items()}, computer="laptop",
                          at=now - 60_000)
    (folder / "Elite").mkdir()
    (folder / f"Elite/elite-{laptop}.json").write_text(json.dumps(doc))


def apply_look():
    """The desktop look a demo shows: dark unless ELITE_DEMO_SCHEME=light, the accent from
    ELITE_DEMO_ACCENT. Written to the in-memory settings only, never to the desktop's.
    Call it once Qt's application object exists: a settings write before that leaves GLib's
    thread contexts out of step with Qt's QML threads, and GLib complains when they stop."""
    from gi.repository import Gio
    backend = Gio.SettingsBackend.get_default()
    if type(backend).__gtype__.name != "GMemorySettingsBackend":
        return
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup("org.gnome.desktop.interface", True) is None:
        return
    s = Gio.Settings.new("org.gnome.desktop.interface")
    s.set_string("color-scheme", "default" if os.environ.get("ELITE_DEMO_SCHEME") == "light" else "prefer-dark")
    accent = os.environ.get("ELITE_DEMO_ACCENT", "")
    schema = s.props.settings_schema
    if accent and schema.has_key("accent-color") and schema.get_key("accent-color").range_check(GLib.Variant("s", accent)):
        s.set_string("accent-color", accent)


class DemoShell(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, (str,))}
    shell_running = True

    # ELITE_DEMO_TAKEOVER=1: the one-time note after taking over copies someone already had (made-up versions).
    # =everbar: the one after Everbar took over from the modules Elite had before, whose copies are removed;
    # =everbar-saved: the same while they are still there, because Everbar hasn't started yet.
    TAKEN = (("everbar", "1.0.0"), ("clipperino", "1.4.0"), ("trayicons", "1.2.0"), ("wheelguard", "1.3.0"), ("spawn", "1.8.2"))
    REPLACED = (("dash-to-panel", "74", "Dash to Panel"), ("just-perfection", "37.0", "Just Perfection"),
                ("deja-window", "2", "Deja Window"), ("extension-list", "50.1", "Extension List"))
    OWN_COPY_TEXT = "You use your own copy of this module, not Elite's, so Elite doesn't update it."
    # ELITE_DEMO_STATES="spawn=error;clipperino=not-installed;wheelguard=off:Another extension ... is on.":
    # modules in other states, each with the reason after a colon, or the usual one.
    STATE_TEXT = {"error": "It stopped with an error.", "not-installed": "Not installed yet.",
                  "unknown": "GNOME Shell isn't running here.", "needs-relogin": "Log out and back in to finish loading it.",
                  "outdated": "This version doesn't support your GNOME version yet."}

    def __init__(self):
        super().__init__()
        self.on = {"fedora-glass", "everbar", "spawn", "clipperino", "wheelguard", "trayicons"}
        self.own = set(filter(None, os.environ.get("ELITE_DEMO_OWN_COPY", "").split(",")))
        self.states = {}
        for part in filter(None, os.environ.get("ELITE_DEMO_STATES", "").split(";")):
            mid, _, rest = part.partition("=")
            state, _, detail = rest.partition(":")
            self.states[mid.strip()] = (state.strip(), detail.strip() or self.STATE_TEXT.get(state.strip(), ""))
        self._seen = os.environ.get("ELITE_DEMO_TAKEOVER") not in ("1", "everbar", "everbar-saved")
        self._glass_answered = False
        # ELITE_DEMO_OFFER=1: the question whether Everbar may take over ("dash-to-panel": only from that one). With
        # ELITE_DEMO_OFFER_LATER=1 a yes waits for the next login. ELITE_DEMO_OFFER_PACKAGE=1: Dash to Panel is a system package.
        ask = os.environ.get("ELITE_DEMO_OFFER", "")
        self.offer = {"names": [name for mid, _v, name in self.REPLACED if ask in ("1", mid)], "answer": "",
                      "packages": [{"name": "Dash to Panel", "command": "sudo dnf remove gnome-shell-extension-dash-to-panel"}]
                      if os.environ.get("ELITE_DEMO_OFFER_PACKAGE") else []} if ask else None
        if ask:
            self.on.discard("everbar")
        # ELITE_DEMO_VERSIONS="spawn=1.8.3;soundmix=0.1.2": the versions people have (else the ones in modules/).
        self.versions = dict(p.strip().split("=", 1) for p in os.environ.get("ELITE_DEMO_VERSIONS", "").split(";") if "=" in p)
        self.runs = {}                  # {module id: the version GNOME runs}, of those that were changed
        self.undo_state = self._undo_state()

    def module_status(self, module):
        version = self.versions.setdefault(module.id, module.version)
        on = module.id in self.on
        if module.id in self.states:
            state, detail = self.states[module.id]
            return Status(on=state in ("on", "error", "needs-relogin"), state=state, detail=detail,
                          installed=state not in ("not-installed", "unknown"), version=version,
                          can_install=state == "not-installed" and self.is_community(module.id))
        if module.id == "everbar" and self.offer:
            yes = self.offer["answer"] == "yes"
            return Status(on=yes, state="needs-relogin" if yes else "off", version=version, offer=dict(self.offer),
                          detail="Everbar takes over the next time you log in." if yes else
                          f"You use {in_words(self.offer['names'])}. Everbar can take over.")
        if module.id in self.own:
            return Status(on=on, state="on" if on else "off", version=version, own_copy=True,
                          detail=self.OWN_COPY_TEXT)
        waits = on and self.runs.get(module.id, version) != version
        return Status(on=on, state="on" if on else "off", version=version, waits=waits,
                      detail=self.STATE_TEXT["needs-relogin"] if waits else "")

    @staticmethod
    def is_community(mid):
        """Elite can have modules from extensions.gnome.org, which GNOME installs and updates. It has none now, so
        ELITE_DEMO_COMMUNITY=clipperino shows one as such."""
        return mid in os.environ.get("ELITE_DEMO_COMMUNITY", "").split(",")

    def takeover_unseen(self):
        return [] if self._seen else self._taken()

    def _taken(self):
        if os.environ.get("ELITE_DEMO_TAKEOVER") in ("everbar", "everbar-saved"):
            return [{"module_id": mid, "version": v, "name": name, "succeeded_by": "everbar"} for mid, v, name in self.REPLACED
                    if mid not in self.own]
        return [{"module_id": mid, "version": v, "elite_version": self.versions.get(mid)} for mid, v in self.TAKEN
                if mid not in self.own]

    def takeover_mark_seen(self):
        self._seen = True

    def takeover_restorable(self):
        return self._taken() if os.environ.get("ELITE_DEMO_TAKEOVER") in ("1", "everbar-saved") else []

    def takeover_backup_folder(self):
        return Path.home() / ".local/share/elite/backup"

    def put_back_own_copy(self, module):
        self.own.add(module.id)
        GLib.idle_add(lambda: self.emit("changed", module.id) and False)
        return [f"Your own copy of {module.name} is back, and Elite leaves it alone. Log out and back in to use it."]

    def use_elite_copy(self, module):
        self.own.discard(module.id)
        GLib.idle_add(lambda: self.emit("changed", module.id) and False)
        return [f"Moved your separate copy of {module.name} to Elite's backup folder. Log out and back in to use "
                "Elite's."]

    # ELITE_DEMO_LOGIN_GLASS=1: the reminder about the glass login screen after the switch on Arch. Turn On
    # then works after a moment; =cancel, =fail and =fallback show the other answers, and
    # =stopped the notice after Everglass's safety check turned it off.
    def login_glass_pending(self):
        if not os.environ.get("ELITE_DEMO_LOGIN_GLASS") or self._glass_answered:
            return None
        if os.environ["ELITE_DEMO_LOGIN_GLASS"] == "stopped":
            return {"switched_at": "", "notified": True, "kind": "stopped",
                    "title": "The glass login screen turned itself off",
                    "why": "The login screen stopped before it was ready, or the PC was powered off while it started."}
        return {"switched_at": "2026-12-10T17:52:42+0000", "notified": True,
                "title": "Turn the glass login screen back on?",
                "why": "If you had it on, switching to Elite turned it off."}

    def login_glass_turn_on(self):
        import time
        time.sleep(float(os.environ.get("ELITE_DEMO_LOGIN_GLASS_WAIT", "1.2")))
        how = os.environ.get("ELITE_DEMO_LOGIN_GLASS")
        if how == "cancel":
            return {"ok": False, "state": "off", "message": "Not changed: the password wasn't given.",
                    "fallback": False, "failed": False}
        if how == "fail":
            return {"ok": False, "state": "off", "fallback": False, "failed": True,
                    "message": "Nothing was changed: it could not be set up, so the normal login screen stays"}
        if how == "fallback":
            return {"ok": False, "state": "", "fallback": True, "failed": True,
                    "message": "Everglass couldn't do it from here. In Everglass, open the Lock page and click "
                               "Turn on glass login screen."}
        self._glass_answered = True
        return {"ok": True, "state": "trial", "fallback": False, "failed": False,
                "message": "The glass login screen is on trial. Log in once after your next restart and it stays on."}

    def login_glass_dismiss(self):
        self._glass_answered = True

    def login_glass_open_fedora_glass(self):
        self.opened_fedora_glass = True

    def keep_old(self, module):
        self.offer["answer"] = "no"

    def set_module(self, module, on):
        if module.id == "everbar" and self.offer:
            if os.environ.get("ELITE_DEMO_OFFER_LATER") == "1":
                self.offer["answer"] = "yes" if on else "no"
                return
            self.offer = None
        (self.on.add if on else self.on.discard)(module.id)
        GLib.idle_add(lambda: self.emit("changed", module.id) and False)

    def install_module(self, module):
        """As GNOME's install dialog would, after a moment: installed and on."""
        import time
        time.sleep(float(os.environ.get("ELITE_DEMO_INSTALL_S", "1.2")))
        if self.states.get(module.id, ("",))[0] != "not-installed":
            raise RuntimeError(f"{module.name} is already installed.")
        answer = os.environ.get("ELITE_DEMO_INSTALL", "")       # =cancel or =offline: GNOME's other answers
        if answer == "cancel":
            return []
        if answer == "offline":
            from .backends.core import InstallError
            raise InstallError("Couldn’t reach extensions.gnome.org. Check your connection and press Install again.")
        self.states.pop(module.id, None)
        self.on.add(module.id)
        GLib.idle_add(lambda: self.emit("changed", module.id) and False)
        return [f"{module.name} is installed from extensions.gnome.org."]

    def open_prefs(self, uuid):
        pass

    # Check and repair: what ELITE_DEMO_STATES breaks, plus ELITE_DEMO_CLASH=1 (another dock is on).
    def _finding(self, code, mid, title, detail, action="fix", command=""):
        return {"key": f"{code}:{mid}", "code": code, "module_id": mid, "title": title, "detail": detail,
                "action": action, "command": command}

    def diagnose(self):
        out = []
        if os.environ.get("ELITE_DEMO_CLASH") == "1" and "clash" not in self.__dict__.setdefault("fixed", set()):
            out.append(self._finding("clash", "everbar", "Ubuntu Dock and Everbar do the same job",
                                     "Turns Ubuntu Dock off, so only Everbar runs."))
        for mid, (state, _detail) in self.states.items():
            name = self._called(mid)
            was = self.undo_state.get(mid, ("",))
            back = f"It was updated from {was[1]}. You can go back to the version before." if was[0] == "updated" else ""
            command = f"elite undo {mid}" if back else ""
            if state == "not-installed":
                out.append(self._finding("not-installed", mid, f"{name} isn’t installed",
                                         "Installs it from extensions.gnome.org with your Elite settings. GNOME asks you "
                                         "to confirm."))
            elif state == "error":
                out.append(self._finding("stopped", mid, f"{name} stopped working",
                                         f"{back} If a new login doesn’t help, this does." if back else
                                         "GNOME starts it again when you log in.", "manual" if back else "login", command))
            elif state == "outdated":
                out.append(self._finding("out-of-date", mid, f"{name} doesn’t support your GNOME version yet",
                                         back or "Its author has to release a version for it. GNOME then installs it by "
                                         "itself.", "manual", command))
        return out

    def repair(self, keys, on_step):
        import time
        results = []
        for f in self.diagnose():
            if f["key"] not in keys:
                continue
            on_step(f["title"])
            time.sleep(float(os.environ.get("ELITE_DEMO_INSTALL_S", "1.2")) / 2)
            declined = f["code"] == "not-installed" and os.environ.get("ELITE_DEMO_INSTALL") == "cancel"
            name = self._called(f["module_id"])
            if f["code"] == "clash":
                self.fixed.add("clash")
            elif not declined:
                self.states.pop(f["module_id"], None)
                self.on.add(f["module_id"])
            results.append({"key": f["key"], "title": f["title"], "module_id": f["module_id"], "ok": not declined,
                            "declined": declined, "message": f"{name} wasn’t installed, as you chose." if declined
                            else "Everbar is running on its own again." if f["code"] == "clash" else f"{name} is back."})
        left = self.diagnose()
        return {"ok": all(r["ok"] for r in results), "results": results, "remaining": left,
                "needs_relogin": any(f["action"] == "login" for f in left)}

    def repair_report(self):
        return "Elite (demo)\n"

    # Undoing an update. ELITE_DEMO_UNDO="trayicons=updated:1.4:1.4.1;spawn=skips:1.9.0;clipperino=can:2.0.3": updated
    # from that version yesterday, went back from it, or can go back to it. After that the version it has now, for
    # "skips" the one before that, and one that is newer still (Arch).
    # ELITE_DEMO_UNDO_ANSWER=cancel (the password), busy (the package manager), changed (1.4.2 came in between, once) or
    # nothing (it works).
    def _undo_state(self):
        state = {}
        for part in filter(None, os.environ.get("ELITE_DEMO_UNDO", "").split(";")):
            mid, _, rest = part.partition("=")
            how, other, now, before, newer = (rest.split(":") + [""] * 4)[:5]
            state[mid.strip()] = (how, other, before, newer)
            if now:
                self.versions[mid.strip()] = now
        return state

    def _called(self, mid):
        return {"trayicons": "Tray Icons", "soundmix": "SoundMix"}.get(mid, mid.title())

    def undo_list(self, *, quick=False, only=None):
        from datetime import UTC, datetime, timedelta

        from .backends.core import import_core
        undo, out = import_core().undo, []
        at = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        for mid, (how, other, before, newer) in self.undo_state.items():
            if only not in (None, mid):
                continue
            now = self.versions.get(mid) or ""
            u = undo.Undo(mid, self._called(mid), now=now, installed=now, password=not self.is_community(mid))
            if how == "skips":
                u.skipping, u.skips, u.newer, u.target, u.back_to = True, other, newer, before, before
            elif how == "updated" or not quick:     # Elite's own notes know nothing of the others
                u.target, u.back_to = other or "x", other
            if how == "updated":
                u.updated_from, u.updated_at, u.recent = other, at, True
            out.append(u.to_dict())
        return out

    def undo_apply(self, mid, newest, now, target):
        import time

        from .backends.core import import_core
        time.sleep(float(os.environ.get("ELITE_DEMO_INSTALL_S", "1.2")))
        answer, name, have = os.environ.get("ELITE_DEMO_UNDO_ANSWER", ""), self._called(mid), self.versions.get(mid) or ""
        said = {"outcome": "changed", "title": "", "text": "", "login": False}
        if answer == "cancel":
            return dict(said, outcome="declined", text="You closed the password dialog, so nothing changed.")
        if answer == "busy":
            raise import_core().undo.UndoError("Your system is installing something else right now. Try again when it is "
                                               "done.", "error: could not lock database: File exists")
        if answer == "changed" and have != "1.4.2":
            self.undo_state[mid], self.versions[mid], have = ("updated", have, "", ""), "1.4.2", "1.4.2"
        if have != now:
            return dict(said, text=f"{name} {have} is installed by now, so nothing was changed.")
        how, other, _before, newer = self.undo_state[mid]
        to = newer or other if newest else "" if target == "x" else target
        self.runs.setdefault(mid, have)
        self.versions[mid] = to
        self.undo_state[mid] = ("updated", have, "", "") if newest else ("skips", other if how == "skips" else have, "", "")
        if mid in self.states:                      # it failed: the version it has now starts at the next login
            self.states[mid] = ("needs-relogin", "")
        login = mid in self.on and self.runs[mid] != to
        return dict(said, outcome="done", login=login,
                    title=f"{name} {to} is installed{'' if newer else ' again'}" if newest else
                          f"{name} is back to {to or 'the version before'}",
                    text="Log out and back in to finish." if login else
                         "GNOME never stopped running that version, so there is nothing else to do." if mid in self.on else
                         "It’s turned off, so there is nothing else to do.")

    def undo_tell(self, mid, title, text):
        pass


class DemoUpdater(GObject.Object):
    __gsignals__ = {"finished": (GObject.SignalFlags.RUN_FIRST, None, (str, str))}
    busy = GObject.Property(type=bool, default=False)
    available = True

    def __init__(self):
        super().__init__()
        self.report = None
        self.checked_at = None

    def check(self):
        self.busy = True
        GLib.timeout_add(400, self._done)

    # ELITE_DEMO_UPDATE_ANSWER=cancel (the password dialog is closed) or fail.
    def install(self):
        answer = os.environ.get("ELITE_DEMO_UPDATE_ANSWER", "")
        if answer not in ("cancel", "fail"):
            self.check()
            return

        def done():
            self.busy, self.cancelled = False, answer == "cancel"
            self.emit("finished", "install", "The update was cancelled." if self.cancelled else
                      "Failed to download spawn: the connection was lost.")
            return False
        self.busy = True
        GLib.timeout_add(400, done)

    def notes(self, homepage, installed="", available=""):
        """Release notes as bridge/whatsnew.py gives them; ELITE_DEMO_NOTES=offline: no connection."""
        if os.environ.get("ELITE_DEMO_NOTES") == "offline":
            from .bridge.whatsnew import NotesError
            raise NotesError("Elite couldn’t reach the project’s page. Check your connection and try again.")

        def item(*texts):
            return [{"kind": "item", "text": t} for t in texts]
        if homepage.endswith("/spawn"):
            return [{"version": "1.9.0", "date": "19 December 2026", "isNew": bool(available),
                     "blocks": item("Search finds apps as you type, with no wait on slow disks.",
                                    "A new compact layout fits twice as many apps.",
                                    "Pinned folders keep their order after an update.")}]
        if homepage.endswith("/clipperino"):
            return [{"version": "2.1.0", "date": "18 December 2026", "isNew": bool(available),
                     "blocks": item("Pin favourite clips to the top of the list.",
                                    "The menu opens at once, however long your history is.")},
                    {"version": "2.0.3", "date": "4 December 2026", "isNew": bool(available),
                     "blocks": item("Large pictures get a small preview.")}]
        return [{"version": available or "1.0.0", "date": "19 December 2026", "isNew": bool(available),
                 "blocks": [{"kind": "text", "text": "Small changes under the hood."}]}]

    def _done(self):
        if os.environ.get("ELITE_DEMO_UPDATES") == "file":
            r = Report(bundle=UpdateInfo("elite", "1.0.0", ""), unknown=True, method="file",
                       message="Elite was installed from a package file, not from a package repository, so there is "
                               "nowhere to check for updates. To update, install the newer Elite package the same way.")
            self.report, self.checked_at, self.busy = r, GLib.DateTime.new_now_local(), False
            self.emit("finished", "check", "")
            return False
        if os.environ.get("ELITE_DEMO_UPDATES") == "arch":
            r = Report(bundle=UpdateInfo("elite", "1.0.0", ""), command="sudo pacman -Syu", unknown=True,
                       message="Elite updates come with your system updates (sudo pacman -Syu).")
            if gnome := os.environ.get("ELITE_DEMO_NEXT_GNOME"):
                r.warning = (f"Your next system update brings GNOME {gnome}, and Elite isn’t ready for it yet. If you update "
                             f"now, GNOME turns off every module that doesn’t support GNOME {gnome}. Your settings stay. "
                             "Wait a few days with the system update to keep them on.")
            self.report, self.checked_at, self.busy = r, GLib.DateTime.new_now_local(), False
            self.emit("finished", "check", "")
            return False
        if os.environ.get("ELITE_DEMO_UPDATES") == "current":
            # Up to date at this build's own version (README screenshots: no made-up versions).
            from . import __version__
            self.report = Report(bundle=UpdateInfo("elite", __version__, __version__))
            self.checked_at, self.busy = GLib.DateTime.new_now_local(), False
            self.emit("finished", "check", "")
            return False
        self.cancelled = False
        # Module updates: each module is a package of its own that updates by itself; Elite stays.
        r = Report(bundle=UpdateInfo("elite", "1.0.0", ""))
        r.modules = {
            "spawn": UpdateInfo("spawn", "1.8.0", "1.9.0", "Faster search and a new compact layout"),
            "clipperino": UpdateInfo("clipperino", "2.0.2", "2.1.0", "Pin favourite clips to the top"),
        }
        if os.environ.get("ELITE_DEMO_UPDATES") == "one":
            del r.modules["spawn"]
        self.report = r
        self.checked_at = GLib.DateTime.new_now_local()
        self.busy = False
        self.emit("finished", "check", "")
        return False


# ---- Data the Qt app's lists name ids with (demo mode only) -------------------------------------------
# What Tray Icons records about icons it has seen (its known-icons key), the other extensions GNOME Shell
# lists, and installed apps, as on a Fedora desktop with these apps. The real app reads all three live.
DEMO_KNOWN_ICONS = (
    '{"key":"Slack_status_icon_1","title":"Slack","iconName":"slack","active":true}',
    '{"key":"Claude_status_icon_1","title":"Claude","iconName":"claude-desktop","active":true}',
    '{"key":"steam","title":"Steam","iconName":"steam","active":true}',
    '{"key":"discord_status_icon_1","title":"Discord","iconName":"discord","active":true}',
    '{"key":"zoom","title":"Zoom","iconName":"Zoom","active":false}',
    '{"key":"spotify-client","title":"Spotify","iconName":"spotify-client","active":true}',
    '{"key":"ext:wheelguard@djshiye.github.io","title":"Wheelguard","iconName":"input-mouse-symbolic","active":true}',
    '{"key":"ext:clipperino@djshiye.github.io","title":"Clipperino","iconName":"edit-paste-symbolic","active":true}',
    '{"key":"ext:everbar-extensions","title":"Everbar extensions","iconName":"application-x-addon-symbolic","active":true}',
    '{"key":"ext:soundmix@djshiye.github.io","title":"SoundMix","iconName":"audio-volume-high-symbolic","active":true}',
    '{"key":"nm-applet","title":"Network","iconName":"nm-signal-75","active":false}',
)
DEMO_OTHER_EXTENSIONS = (
    {"uuid": "background-logo@fedorahosted.org", "name": "Background Logo"},
    {"uuid": "launch-new-instance@gnome-shell-extensions.gcampax.github.com", "name": "Launch new instance"},
    {"uuid": "places-menu@gnome-shell-extensions.gcampax.github.com", "name": "Places Status Indicator"},
    {"uuid": "apps-menu@gnome-shell-extensions.gcampax.github.com", "name": "Apps Menu"},
    {"uuid": "window-list@gnome-shell-extensions.gcampax.github.com", "name": "Window List"},
)
DEMO_INSTALLED_APPS = (
    {"id": "org.gnome.Nautilus.desktop", "name": "Files", "icon": "org.gnome.Nautilus"},
    {"id": "org.mozilla.firefox.desktop", "name": "Firefox", "icon": "org.mozilla.firefox"},
    {"id": "org.gnome.Settings.desktop", "name": "Settings", "icon": "org.gnome.Settings"},
    {"id": "org.gnome.Software.desktop", "name": "Software", "icon": "org.gnome.Software"},
    {"id": "org.gnome.TextEditor.desktop", "name": "Text Editor", "icon": "org.gnome.TextEditor"},
    {"id": "org.gnome.Calculator.desktop", "name": "Calculator", "icon": "org.gnome.Calculator"},
    {"id": "com.slack.Slack.desktop", "name": "Slack", "icon": "slack"},
    {"id": "steam.desktop", "name": "Steam", "icon": "steam"},
    {"id": "spotify.desktop", "name": "Spotify", "icon": "spotify-client"},
    {"id": "org.gnome.Extensions.desktop", "name": "Extensions", "icon": "org.gnome.Extensions"},
)
