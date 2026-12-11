"""Bridge jobs the GTK app did on its own: the update check at launch, the shell telling the app about changes
and messages, a settings store's problems, Open settings, and modules skipped at load, each said as a toast."""
from __future__ import annotations

from gi.repository import GObject

from elite_app import demo

from ._bridge_fixtures import spin
from .test_bridge_store import FakeUpdater, env, make, schemas  # noqa: F401 - fixtures


class MessagingShell(demo.DemoShell):
    """The demo shell, which can also say things (the app's own shell backend can, the demo's can't)."""
    __gsignals__ = {"message": (GObject.SignalFlags.RUN_FIRST, None, (str,))}


class NoUpdater(GObject.Object):
    """No way to update here (a package file install): never checks."""
    __gsignals__ = {"finished": (GObject.SignalFlags.RUN_FIRST, None, (str, str))}
    available, busy = False, False

    def __init__(self):
        super().__init__()
        self.report, self.checked_at, self.checks = None, None, 0

    def check(self):
        self.checks += 1


def test_an_update_check_starts_at_launch_when_an_updater_is_available(env):  # noqa: F811
    b = make(env, updater=FakeUpdater())
    assert b.updatePhase == "idle"
    b.start()
    assert b.updatePhase == "checking"
    assert spin(lambda: b.updatePhase == "idle" and b.update["update_available"] is True)


def test_no_update_check_starts_at_launch_without_an_updater(env):  # noqa: F811
    updater = NoUpdater()
    b = make(env, updater=updater)
    b.start()
    spin()
    assert b.updatePhase == "idle" and updater.checks == 0


def test_the_shells_changed_signal_refreshes_the_module_statuses(env):  # noqa: F811
    shell = demo.DemoShell()
    b = make(env, shell)
    assert b.statuses["spawn"]["on"] is True
    shell.on.discard("spawn")                      # changed behind the app's back, then the shell says so
    assert b.statuses["spawn"]["on"] is True
    shell.emit("changed", "spawn")
    assert spin(lambda: b.statuses["spawn"]["on"] is False)
    assert b.statuses["spawn"]["state"] == "off"


def test_the_shells_message_becomes_a_toast(env):  # noqa: F811
    shell = MessagingShell()
    b = make(env, shell)
    shell.emit("message", "Log out and back in to finish loading Spawn.")
    assert b.toasts == ["Log out and back in to finish loading Spawn."]


def test_a_settings_stores_problem_becomes_a_toast(env):  # noqa: F811
    b = make(env)
    b._stores["dash-to-panel"].emit("problem", "Couldn't apply the change: no such key")
    assert b.toasts == ["Couldn't apply the change: no such key"]


def test_open_settings_asks_the_shell_to_open_the_modules_settings(env):  # noqa: F811
    opened = []

    class Shell(demo.DemoShell):
        def open_prefs(self, uuid):
            opened.append(uuid)

    b = make(env, Shell())
    mod = next(m for m in b._mods if m.id == "dash-to-panel")
    assert mod.has_extension_prefs
    assert b.openSettings("dash-to-panel") == ""
    assert opened == [mod.uuid]


def test_open_settings_that_fails_says_so_in_a_sentence(env):  # noqa: F811
    class Shell(demo.DemoShell):
        def open_prefs(self, uuid):
            raise RuntimeError("GNOME Shell didn't answer")

    b = make(env, Shell())
    assert b.openSettings("dash-to-panel") == "GNOME Shell didn't answer."
    assert b.openSettings("no-such-module") == "That module isn’t installed."


def test_modules_skipped_at_load_get_one_toast_each_and_no_more_than_three(env):  # noqa: F811
    b = make(env, problems=["one.json: bad", "two.json: bad"])
    b.start()
    assert b.toasts == ["Skipped a module: one.json: bad", "Skipped a module: two.json: bad"]
    many = make(env, problems=[f"m{i}.json: bad" for i in range(6)])
    many.start()
    assert many.toasts == [f"Skipped a module: m{i}.json: bad" for i in range(3)]
