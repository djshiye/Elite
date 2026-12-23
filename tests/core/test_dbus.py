"""The real D-Bus code paths (elite.shell.ShellExtensions, elite.updates.PackageKit) against stand-in services
on a private bus."""

import json
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO  # noqa: F401  (environment first)

from gi.repository import Gio, GLib

from elite import updates
from elite.shell import ExtensionState, ShellError, ShellExtensions

HERE = Path(__file__).resolve().parent


@unittest.skipUnless(shutil.which("dbus-daemon"), "dbus-daemon is not installed")
class DBus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                                   stdout=subprocess.PIPE, text=True)
        cls.address = cls.bus.stdout.readline().strip()
        cls.svc = subprocess.Popen([sys.executable, str(HERE / "fake_dbus_services.py"), cls.address],
                                   stdout=subprocess.PIPE, text=True)
        assert cls.svc.stdout.readline().strip() == "ready"
        cls.conn = Gio.DBusConnection.new_for_address_sync(
            cls.address,
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        for _ in range(50):   # wait until the names are owned
            if ShellExtensions(cls.conn).available() and updates.PackageKit(cls.conn).available():
                break
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.svc.terminate()
        cls.svc.wait()
        cls.bus.terminate()
        cls.bus.wait()
        cls.bus.stdout.close()
        cls.svc.stdout.close()

    def calls(self):
        res = self.conn.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.example.Test",
                                  "Calls", None, GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE, 2000, None)
        return json.loads(res.unpack()[0])

    def test_shell_extensions(self):
        sh = ShellExtensions(self.conn)
        self.assertTrue(sh.available())
        self.assertEqual(sh.shell_version(), "51.1")
        info = sh.info("panel@test.example")
        self.assertEqual(info["state"], ExtensionState.INACTIVE)      # sent as a double, read as an int
        self.assertIsInstance(info["state"], int)
        self.assertEqual(info["version-name"], "74")
        self.assertEqual(sh.info("unknown@test.example"), {})
        self.assertEqual(set(sh.list()), {"panel@test.example", "broken@test.example"})
        self.assertEqual(sh.errors("broken@test.example"), ["TypeError: x is undefined"])

        seen = []
        handle = sh.subscribe(lambda uuid, st: seen.append((uuid, st["state"])))
        self.assertTrue(sh.enable("panel@test.example"))
        self.assertFalse(sh.enable("unknown@test.example"))
        ctx = GLib.MainContext.default()
        deadline = time.time() + 2
        while not seen and time.time() < deadline:
            ctx.iteration(False)
            time.sleep(0.01)
        sh.unsubscribe(handle)
        self.assertEqual(seen, [("panel@test.example", ExtensionState.ACTIVE)])
        self.assertEqual(sh.info("panel@test.example")["state"], ExtensionState.ACTIVE)
        self.assertTrue(sh.disable("panel@test.example"))

        sh.open_prefs("panel@test.example", "wayland:xyz", modal=True)
        call = [c for c in self.calls() if c[0] == "OpenExtensionPrefs"][-1]
        self.assertEqual(call[1][:2], ["panel@test.example", "wayland:xyz"])
        self.assertEqual(call[1][2], {"modal": True})
        self.assertEqual(call[2], "/org/gnome/Shell/Extensions")       # the prefs helper, out of the Shell
        state_calls = {c[2] for c in self.calls() if c[0] in ("GetExtensionInfo", "EnableExtension", "ListExtensions")}
        self.assertEqual(state_calls, {"/org/gnome/Shell"})              # everything else asks the Shell itself
        with self.assertRaisesRegex(ShellError, "does not exist"):
            sh.open_prefs("unknown@test.example")

        self.assertTrue(sh.user_extensions_enabled())
        sh.set_user_extensions_enabled(False)
        self.assertFalse(sh.user_extensions_enabled())
        sh.set_user_extensions_enabled(True)

    def test_shell_not_running(self):
        # A bus without the Shell: available() is False, not an exception.
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                               stdout=subprocess.PIPE, text=True)
        try:
            addr = bus.stdout.readline().strip()
            conn = Gio.DBusConnection.new_for_address_sync(
                addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None, None)
            sh = ShellExtensions(conn, timeout_ms=1000)
            self.assertFalse(sh.available())
            with self.assertRaises(ShellError):
                sh.info("panel@test.example")
            self.assertFalse(updates.PackageKit(conn).available())
            info = updates.check(packagekit=updates.PackageKit(conn), family="fedora")
            self.assertEqual((info.method, info.update_available), ("none", None))
            self.assertEqual(info.command, "sudo dnf upgrade --refresh elite " + " ".join(updates.MODULE_PACKAGES))
            conn.close_sync(None)
        finally:
            bus.terminate()
            bus.wait()
            bus.stdout.close()

    def test_packagekit_check_and_trusted_update(self):
        pk = updates.PackageKit(self.conn)
        info = updates.check(packagekit=pk, family="fedora")
        self.assertEqual(info.method, "packagekit")
        self.assertTrue(info.update_available)
        self.assertEqual(info.available, "0.2.0")
        # Each module is a package of its own: its update is named with its own version.
        self.assertEqual(info.message, "Elite 0.2.0 and Clipperino 2.0.4 are available.")
        self.assertEqual([(m["id"], m["available"]) for m in info.modules], [("clipperino", "2.0.4")])
        # The check asks for fresh repository indexes first (without forcing a download of
        # indexes that are still fresh), so it sees a release published minutes ago.
        names = [c[0] for c in self.calls() if c[0] in ("RefreshCache", "GetUpdates")]
        self.assertEqual(names[-2:], ["RefreshCache", "GetUpdates"])
        self.assertIn(["RefreshCache", [False]], self.calls())

        result = updates.apply(packagekit=pk, family="fedora")
        self.assertEqual(result.message,
                         "Elite 0.2.0 and Clipperino 2.0.4 are installed. Log out and back in to finish.")
        mine = [c for c in self.calls() if c[0] in ("SetHints", "UpdatePackages")]
        self.assertIn(["SetHints", [["interactive=true"]]], mine)
        # Elite and the module packages it installs update together; other packages never.
        self.assertEqual(mine[-1], ["UpdatePackages", [updates.PK_TRANSACTION_FLAG_ONLY_TRUSTED,
                                                       ["elite;0.2.0-1.fc45;noarch;elite",
                                                        "clipperino;2.0.4-1.fc45;noarch;clipperino"]]])

    def test_a_closed_password_dialog_is_cancelled_and_every_other_no_is_a_failure(self):
        pk = updates.PackageKit(self.conn)

        def answer(package):
            with self.assertRaises(updates.UpdateError) as caught:
                pk._transaction("UpdatePackages",
                                GLib.Variant("(tas)", (updates.PK_TRANSACTION_FLAG_ONLY_TRUSTED, [package])), 5, True)
            return type(caught.exception), str(caught.exception)
        self.assertEqual(answer("closed;1;noarch;x"), (updates.Cancelled, "The update was cancelled."))
        self.assertEqual(answer("no-polkit;1;noarch;x"),
                         (updates.UpdateError, "Failed to check for authentication: no answer"))
        self.assertEqual(answer("offline;1;noarch;x"), (updates.UpdateError, "No network"))

    def test_installed_from_a_file_is_not_called_up_to_date(self):
        # apt reports a package installed from a file as "manual:local": no repository, so no updates can come.
        pk = updates.PackageKit(self.conn)
        with mock.patch.object(updates, "PACKAGE_NAMES", ("elite-from-file",)), \
                mock.patch.object(updates, "MODULE_PACKAGES", ()):
            self.assertIs(pk.elite_from_repository(), False)
            info = updates.check(packagekit=pk, family="debian")
            self.assertEqual((info.method, info.update_available, info.command), ("file", None, None))
            self.assertEqual(info.message, updates.FROM_FILE)
            before = len([c for c in self.calls() if c[0] == "UpdatePackages"])
            result = updates.apply(packagekit=pk, family="debian")
            self.assertEqual((result.method, result.update_available, result.message),
                             ("file", None, updates.FROM_FILE))
            self.assertEqual(len([c for c in self.calls() if c[0] == "UpdatePackages"]), before)

    def test_from_a_repository_with_nothing_new_is_up_to_date(self):
        pk = updates.PackageKit(self.conn)
        with mock.patch.object(updates, "PACKAGE_NAMES", ("elite-in-repo",)), \
                mock.patch.object(updates, "MODULE_PACKAGES", ()):
            self.assertIs(pk.elite_from_repository(), True)
            info = updates.check(packagekit=pk, family="debian")
            self.assertEqual((info.method, info.update_available, info.message),
                             ("packagekit", False, "Elite is up to date."))
        # A package PackageKit doesn't know at all: it can't say, so the plain answer stands.
        with mock.patch.object(updates, "PACKAGE_NAMES", ("not-a-package",)), \
                mock.patch.object(updates, "MODULE_PACKAGES", ()):
            self.assertIsNone(pk.elite_from_repository())
            self.assertIs(updates.check(packagekit=pk, family="debian").update_available, False)

    def test_packagekit_refuses_untrusted(self):
        pk = updates.PackageKit(self.conn)
        with self.assertRaisesRegex(updates.UpdateError, "untrusted packages are not allowed"):
            pk._transaction("UpdatePackages", GLib.Variant("(tas)", (0, ["elite;0.2.0-1.fc45;noarch;elite"])),
                            10, True)

    def test_arch_reports_the_command(self):
        info = updates.apply(family="arch")
        self.assertEqual(info.method, "pacman")
        self.assertEqual(info.command, "sudo pacman -Syu")


if __name__ == "__main__":
    unittest.main()
