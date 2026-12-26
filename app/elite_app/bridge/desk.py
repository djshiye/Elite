"""This computer's modules and their settings, as samesetup.py reads and changes them.

Made by the app from what it holds anyway, and by the step that runs while the app is closed (samefolder.main) from
the same models without a window. No Qt.
"""

from __future__ import annotations

import os

from ..backends.store import JsonStore
from . import restorepoints, samesetup, setupfile, variants
from .modules import sentence


class Desk:
    """models: {module id: ModuleModel}. values(): {module id: {key: value}}, as they are or are about to be; written(id,
    key): one was changed. status(id): (installed, on). turn(id, on): "" or a sentence. before_change(): called once
    before anything is changed. screens: whether the connected screens are known; while they aren't, what the main one
    shows can't be told."""

    def __init__(self, models: dict, values, *, status, turn, written, before_change=lambda: None, screens: bool = True):
        self.models, self.values, self.status, self.turn, self.written = models, values, status, turn, written
        self.before_change, self.screens = before_change, screens

    def now(self) -> dict[str, dict]:
        """{module id: {"values": {key: value}, "changed": the keys not at Elite's default, "raw": {key: a mark that
        moves only when the setting itself changes, for one each screen has its own value of}}} of every module
        that is installed and can be read, and has its old settings if it took over from another one."""
        out, all_values = {}, self.values()
        for mid, model in self.models.items():
            if not getattr(model.store, "available", False) or not self.status(mid)[0] \
                    or model.waits_for_old_settings():
                continue
            values = {k: v for k, v in (all_values.get(mid) or {}).items()
                      if not setupfile.is_state(mid, k) and (self.screens or k not in model.adapters)}
            out[mid] = {"values": values, "changed": {k for k in restorepoints.changed_keys(model, values) if k in values},
                        "raw": {k: samesetup.mark(ad.raw()) for k, ad in model.adapters.items() if k in values}}
        return out

    def on(self, mid: str) -> bool:
        return bool(self.status(mid)[1])

    def default(self, mid: str, key: str):
        return (self.models[mid].row(key) or {}).get("default")

    def at_default(self, mid: str, key: str) -> bool:
        """Whether the setting is at a default now, Elite's or the module's own, written down or not."""
        model = self.models[mid]
        value = model.value(key)
        return not model.is_stored(key) or any(
            restorepoints.same(value, d) for d in (self.default(mid, key), model.own_default(key)))

    def glass(self) -> dict[str, frozenset[str]]:
        """The settings of other modules that Everglass works out by itself here while it is on."""
        if setupfile.GLASS not in self.models or not self.status(setupfile.GLASS)[0]:
            return {}
        store = self.models[setupfile.GLASS].store
        return setupfile.glass_keeps(True, store.stored("targets") if isinstance(store, JsonStore) else None)

    def why_not(self, mid: str, key: str, value) -> str:
        """"" when the value can be set here, "unknown" when this Elite can't use it, "absent" when it names a picture
        this computer doesn't have, "commands" when it would add a command this computer doesn't have yet."""
        try:
            self.models[mid].check(key, value)
        except variants.ValueMismatch:
            return "unknown"
        if isinstance(value, str) and value.startswith("/") and not os.path.exists(value):
            return "absent"
        return "commands" if self.new_commands(mid, key, value) else ""

    def new_commands(self, mid: str, key: str, value) -> list[tuple[str, str]]:
        return setupfile.new_commands(mid, key, value, self.models[mid].value(key))

    def load(self, mid: str, writes: dict, resets: list[str]) -> str:
        """Write some settings of one module and put others back to Elite's defaults. Returns "" or why not all of it."""
        model = self.models[mid]
        try:
            model.check_change(writes, resets)
        except ValueError as err:
            return sentence(err)
        errors = model.change(writes, resets)
        for key in (*resets, *writes):
            self.written(mid, key)
        return errors[0] if errors else ""

    def raw(self, mid: str, key: str) -> dict:
        """What a setting that each screen has its own value of is stored as."""
        return self.models[mid].adapters[key].raw()

    def put_raw(self, mid: str, key: str, raw: dict) -> str:
        try:
            self.models[mid].adapters[key].set_raw(raw)
        except Exception as err:  # noqa: BLE001 - said by the caller
            return sentence(err)
        self.written(mid, key)
        return ""
