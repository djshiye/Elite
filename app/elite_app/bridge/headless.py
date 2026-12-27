"""This computer's modules and settings without a window, for the steps systemd runs: a restore point at login
(restorepoints.main) and the same setup while the app is closed (samefolder.main). No Qt."""

from __future__ import annotations

import functools
import logging

from . import restorepoints
from .modules import ModuleModel, Screens, connected_screens, load_generated, sentence

log = logging.getLogger("elite.headless")


class Computer:
    def __init__(self, bus=None, state_dir=None):
        """bus: the session bus, to ask GNOME for the screens; None at login, before there are any. state_dir: Elite's own,
        for a step that changes settings."""
        from ..backends.select import real_backends
        self.state_dir = state_dir
        self.shell, _updater, self.modules, _problems = real_backends()
        core = getattr(self.shell, "core", None)
        self.session, self.elite = getattr(core, "session", None), str(getattr(core, "__version__", ""))
        self.statuses = {m.id: self.shell.module_status(m) for m in self.modules}
        self.screens = Screens(connected_screens(bus))

    def is_login_screen(self) -> bool:
        return bool(self.session and self.session.is_login_screen())

    def versions(self, *, pending: bool = True) -> dict[str, str]:
        return restorepoints.versions_now(self.modules, self.statuses, self.elite, pending=pending)

    @functools.cached_property
    def models(self) -> dict[str, ModuleModel]:
        from ..backends.store import open_store
        from ..registry import load_presentation
        pres, generated, out = load_presentation(), load_generated(), {}
        for m in self.modules:
            try:
                p = pres.get(m.id) if isinstance(pres.get(m.id), dict) else {}
                model = ModuleModel(m, open_store(m, getattr(self.statuses[m.id], "path", None)), p, generated, "", self.screens)
                self.values[m.id] = model.values()
                out[m.id] = model
            except Exception as err:  # noqa: BLE001 - one module never costs the others theirs
                log.warning("settings of %s can't be read: %s", m.id, err)
        return out

    @functools.cached_property
    def values(self) -> dict[str, dict]:
        return {}

    def _status_of(self, mid: str) -> tuple[bool, bool]:
        """(installed, on). One that waits to take over from older extensions isn't here yet (following.desk)."""
        st = self.statuses[mid]
        return st.installed and not st.offer, st.on

    def snapshot(self) -> dict[str, dict]:
        return restorepoints.capture({mid: m for mid, m in self.models.items() if not self.statuses[mid].offer}, self.values,
                                     {mid: st.on for mid, st in self.statuses.items()})

    @staticmethod
    def settings_are_kept() -> bool:
        """False when GLib fell back to settings in memory (no dconf here): everything would look as if it were at
        its default."""
        from gi.repository import Gio
        return type(Gio.SettingsBackend.get_default()).__gtype__.name != "GMemorySettingsBackend"

    def _files(self) -> list:
        """The settings files that a command of the module's own puts on the desktop."""
        from ..backends.store import JsonStore
        return [(mid, model.store) for mid, model in self.models.items() if isinstance(model.store, JsonStore)]

    def desk(self, keep):
        """keep(): called before anything is changed (samefolder.Session)."""
        from .desk import Desk
        by_id, models = {m.id: m for m in self.modules}, self.models
        for mid, store in self._files():
            store.connect("problem", lambda _s, text, mid=mid: log.warning("%s: %s", mid, text))
            store.follow(lambda mid=mid: self.statuses[mid].on, lambda: None, lambda: None, self.state_dir / f"{mid}-waits.json")

        def turn(mid, on):
            try:
                self.shell.set_module(by_id[mid], on)
            except Exception as err:  # noqa: BLE001 - said in the log
                return f"Couldn’t turn {by_id[mid].name} {'on' if on else 'off'}: {sentence(err)}"
            finally:
                self.statuses[mid] = self.shell.module_status(by_id[mid])
            return ""

        def written(mid, key):
            self.values[mid][key] = models[mid].value(key)

        def before_change():
            keep()
            if restorepoints.due_same(self.state_dir):
                restorepoints.save(self.state_dir, restorepoints.build(
                    self.snapshot(), reason="same", updates=[], elite=self.elite, versions=self.versions(pending=False)))
        return Desk(models, lambda: self.values, status=self._status_of,
                    turn=turn, written=written, before_change=before_change, screens=bool(self.screens.connected))

    def finish(self) -> None:
        """Before the process ends: every change is written, and Everglass's own command has put its on."""
        from gi.repository import Gio, GLib
        for _mid, store in self._files():
            store.applier.catch_up()                # it may have been turned on just now
            store.applier.hurry()
            while store.applier.busy:               # a command that hangs is given up
                GLib.MainContext.default().iteration(True)
            store.applier.finish()
        Gio.Settings.sync()
