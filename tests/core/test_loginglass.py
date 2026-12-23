"""The reminder about the glass login screen after the switch to Elite on Arch (elite.loginglass).

The pacman logs in fixtures/pacman were written by real pacman 7.1 (archlinux:latest, offline, with
stand-in packages named fedora-glass, trayicons and elite that conflict, replace and provide as
Elite's PKGBUILD does): the switch by pacman -Syu, by a yes to pacman -S's conflict question, by
pacman -R fedora-glass first, a fresh install, and a reinstall.
"""

import ast
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import FIXTURES, REAL_HELPER, REPO, fresh_dirs

from elite import cli, glass_login_on, loginglass, takeover
from elite.state import State

LOGS = FIXTURES / "pacman"
SYU = "2026-12-10T17:52:42+0000"         # Elite's install by pacman -Syu in switch-then-update.log
OFF = {"state": "off", "available": True, "leaving": False, "stopped": ""}


def pacman_db(root: Path, name: str = "elite", installed: str = "1796925163") -> Path:
    db = root / "pacman-local"
    d = db / f"{name}-0.2.0-1"
    d.mkdir(parents=True, exist_ok=True)
    desc = (LOGS / "elite-desc").read_text().replace("%NAME%\nelite\n", f"%NAME%\n{name}\n")
    (d / "desc").write_text(desc.replace("1796925163", installed))
    return db


class LastSwitch(unittest.TestCase):
    def test_pacman_syu_replacing_fedora_glass(self):
        # Then an update of Elite: still the same switch.
        self.assertEqual(loginglass.last_switch(LOGS / "switch-then-update.log"), SYU)

    def test_fresh_install(self):
        self.assertIsNone(loginglass.last_switch(LOGS / "fresh.log"))

    def test_fedora_glass_removed_by_hand_just_before(self):
        self.assertEqual(loginglass.last_switch(LOGS / "removed-first.log"), "2026-12-10T17:52:43+0000")

    def test_fedora_glass_removed_long_before_is_no_switch(self):
        text = (LOGS / "removed-first.log").read_text().splitlines()
        # The removal (lines 6 to 10) a week earlier.
        text[5:10] = [line.replace("2026-12-10T", "2026-12-03T") for line in text[5:10]]
        log = fresh_dirs() / "pacman.log"
        log.write_text("\n".join(text) + "\n")
        self.assertIsNone(loginglass.last_switch(log))

    def test_reinstall_after_removing_elite_is_no_switch(self):
        self.assertIsNone(loginglass.last_switch(LOGS / "switch-then-reinstall.log"))

    def test_no_log(self):
        self.assertIsNone(loginglass.last_switch(fresh_dirs() / "missing.log"))

    def test_log_ending_inside_the_transaction(self):
        lines = (LOGS / "switch-then-update.log").read_text().splitlines()
        cut = next(i for i, line in enumerate(lines) if "installed elite" in line) + 1
        log = fresh_dirs() / "pacman.log"
        log.write_text("\n".join(lines[:cut]) + "\n")
        self.assertEqual(loginglass.last_switch(log), SYU)

    def test_only_the_end_of_a_long_log_is_read(self):
        data = (LOGS / "switch-then-update.log").read_bytes()
        log = fresh_dirs() / "pacman.log"
        filler = b"[2020-01-01T00:00:00+0000] [ALPM] installed filler (1-1)\n" * 5000
        log.write_bytes(filler + b"\xff\xfe junk\n" + data)
        with mock.patch.object(loginglass, "LOG_TAIL", len(data) + 30):
            self.assertEqual(loginglass.last_switch(log), SYU)
        # Cut inside the switch: what is left still reads as one.
        start = data.index(b"[ALPM] removed trayicons")
        with mock.patch.object(loginglass, "LOG_TAIL", len(data) - start + 10):
            self.assertEqual(loginglass.last_switch(log), SYU)


class InstallKey(unittest.TestCase):
    def test_elite_installed_by_pacman(self):
        self.assertEqual(loginglass._install_key(pacman_db(fresh_dirs())), "1796925163")

    def test_not_arch(self):
        self.assertIsNone(loginglass._install_key(fresh_dirs() / "nothing-here"))

    def test_a_package_with_a_longer_name_is_not_elite(self):
        self.assertIsNone(loginglass._install_key(pacman_db(fresh_dirs(), name="elite-extras")))


class HelperStatus(unittest.TestCase):
    def helper(self, script: str, mode: int = 0o755) -> Path:
        path = fresh_dirs() / "fedora-glass-login"
        path.write_text("#!/bin/sh\n" + script + "\n")
        path.chmod(mode)
        return path

    def test_the_answer_is_checked(self):
        answer = {"version": 1, "available": True, "why": "", "state": "off", "stopped": "", "values": None,
                  "picture_sha256": "", "leaving": False}
        path = self.helper(f"echo '{json.dumps(answer)}'")
        with mock.patch.object(loginglass, "_root_owned", return_value=True):
            self.assertEqual(loginglass.helper_status(path), OFF)
            for bad in ("echo '{\"state\": \"maybe\", \"available\": true}'", "echo nonsense", "exit 1",
                        "echo '[1]'", "echo '{\"state\": \"off\", \"available\": \"yes\"}'"):
                self.assertIsNone(loginglass.helper_status(self.helper(bad)), bad)

    def test_only_a_helper_nobody_else_can_change_is_run(self):
        path = self.helper("echo '{\"state\": \"off\", \"available\": true}'", mode=0o775)
        self.assertFalse(loginglass._root_owned(path))
        self.assertIsNone(loginglass.helper_status(path))
        self.assertIsNone(loginglass.helper_status(path.with_name("missing")))


class Reminder(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.db = pacman_db(self.root)
        self.log = LOGS / "switch-then-update.log"
        self.status = dict(OFF)

    def pending(self, **kw):
        kw.setdefault("log", self.log)
        kw.setdefault("db", self.db)
        return loginglass.pending(status=lambda: dict(self.status) if self.status else None, **kw)

    def test_due_after_the_switch(self):
        r = self.pending()
        self.assertEqual((r.switched_at, r.notified), (SYU, False))
        self.assertEqual(State().load().login_glass, {"key": "1796925163", "switched": SYU})
        self.assertIsNotNone(self.pending())             # until answered

    def test_not_on_fedora_or_ubuntu(self):
        self.assertIsNone(self.pending(db=self.root / "no-pacman"))
        self.assertEqual(State().load().login_glass, {})

    def test_not_after_a_fresh_install(self):
        self.assertIsNone(self.pending(log=LOGS / "fresh.log"))

    def test_nothing_to_offer(self):
        for status in ({**OFF, "available": False}, {**OFF, "leaving": True}, {**OFF, "stopped": "crash"}, None):
            self.status = status
            self.assertIsNone(self.pending(), status)
        self.status = dict(OFF)
        self.assertIsNotNone(self.pending())             # none of those was an answer

    def test_found_on_counts_as_an_answer(self):
        self.status = {**OFF, "state": "trial"}
        self.assertIsNone(self.pending())
        self.status = dict(OFF)                          # turned off later, on purpose
        self.assertIsNone(self.pending())
        self.assertEqual(State().load().login_glass["done"], "found-on")

    def test_dismissed(self):
        self.assertIsNotNone(self.pending())
        loginglass.dismiss()
        self.assertIsNone(self.pending())

    def test_the_log_is_read_once_per_install_or_update(self):
        with mock.patch.object(loginglass, "last_switch", wraps=loginglass.last_switch) as read:
            self.pending()
            self.pending()
            self.assertEqual(read.call_count, 1)
            pacman_db(self.root, installed="1796999999")      # an update of Elite
            loginglass.notify(log=self.log, db=self.db, status=lambda: dict(OFF), send=lambda *a: True)
            self.assertEqual(read.call_count, 2)
        self.assertEqual(self.pending().notified, True)       # the same switch: already told

    def test_another_switch_asks_again(self):
        loginglass.dismiss()
        pacman_db(self.root, installed="1797000000")
        self.assertIsNone(self.pending())                     # the same switch, answered
        pacman_db(self.root, installed="1797100000")
        self.assertIsNotNone(self.pending(log=LOGS / "removed-first.log"))


class Notify(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.kw = {"log": LOGS / "switch-then-update.log", "db": pacman_db(self.root), "status": lambda: dict(OFF)}

    def test_once(self):
        sent = []
        with mock.patch.object(takeover, "_send_notification", side_effect=lambda *a: sent.append(a) or True):
            self.assertTrue(loginglass.notify(**self.kw))
            self.assertFalse(loginglass.notify(**self.kw))
        self.assertEqual(sent, [(loginglass.TITLE, loginglass.WHY, "login-glass")])
        self.assertIsNotNone(loginglass.pending(**self.kw))   # the app still shows the card

    def test_tried_again_when_it_couldnt_be_shown(self):
        self.assertFalse(loginglass.notify(send=lambda *a: False, **self.kw))
        self.assertTrue(loginglass.notify(send=lambda *a: True, **self.kw))

    def test_nothing_when_not_due(self):
        loginglass.dismiss()
        self.assertFalse(loginglass.notify(send=lambda *a: self.fail("sent"), **self.kw))


class Due(unittest.TestCase):
    """Everywhere, not only on Arch: the glass is off, and the person may not know."""

    def setUp(self):
        self.root = fresh_dirs()
        self.status = dict(OFF)

    def due(self):
        return loginglass.due(status=lambda: dict(self.status), db=self.root / "no-pacman")

    def notify(self):
        sent = []
        loginglass.notify(send=lambda *a: sent.append(a) or True, status=lambda: dict(self.status),
                          db=self.root / "no-pacman")
        return sent

    def test_its_safety_check_turned_it_off(self):
        """A forced power-off on 2026-12-21 was taken for a crash, and nobody was told."""
        self.status["stopped"] = "crash"
        r = self.due()
        self.assertEqual((r.kind, r.title), ("stopped", "The glass login screen turned itself off"))
        self.assertIn("powered off", r.why)
        self.assertEqual(self.notify(), [(r.title, r.why)])
        self.assertEqual(self.notify(), [])                   # said once
        self.assertEqual(self.due().kind, "stopped")          # the app's card stays until it is answered
        loginglass.dismiss()
        self.assertIsNone(self.due())

    def test_every_new_stop_is_said(self):
        self.status["stopped"] = "crash"
        self.notify()
        loginglass.dismiss()
        self.status.update(state="on", stopped="")
        self.assertIsNone(self.due())
        self.status.update(state="off", stopped="crash")
        self.assertEqual(len(self.notify()), 1)
        # Turned on, and stopped again before Elite ever saw it on.
        loginglass._answer("turned-on", None)
        self.assertEqual(len(self.notify()), 1)

    def test_switched_off_by_hand_at_boot(self):
        self.status["stopped"] = "kernel-arg"
        self.assertIsNone(self.due())

    def test_offered_once_where_it_was_never_on(self):
        self.assertEqual(self.due().kind, "offer")
        self.assertEqual(len(self.notify()), 1)
        self.assertEqual(self.notify(), [])
        loginglass.dismiss()
        self.assertIsNone(self.due())

    def test_turned_off_on_purpose_later_is_never_asked(self):
        self.status["state"] = "trial"
        self.assertIsNone(self.due())
        self.status["state"] = "off"
        self.assertIsNone(self.due())

    def test_where_it_cant_be_on(self):
        for change in ({"available": False}, {"available": False, "stopped": "gnome-version"}, {"leaving": True}):
            self.status = {**OFF, **change}
            self.assertIsNone(self.due(), change)


class FirstInstall(unittest.TestCase):
    """packaging/login-glass-first-install.sh against a stand-in for Fedora Glass's helper."""

    def run_it(self, booted=True, **status):
        root = fresh_dirs()
        helper = root / "usr/libexec/fedora-glass-login"
        helper.parent.mkdir(parents=True)
        if booted:
            (root / "run/systemd/system").mkdir(parents=True)
        answer = json.dumps({**OFF, **status})
        helper.write_text(f"#!/bin/sh\n[ $1 = status ] && echo '{answer}' || echo \"$@\" >> {root}/ran\n")
        helper.chmod(0o755)
        p = subprocess.run(["sh", str(REPO / "packaging/login-glass-first-install.sh"), str(root)],
                           capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        ran = root / "ran"
        return ran.read_text() if ran.exists() else ""

    def test_turns_it_on(self):
        self.assertEqual(self.run_it(), 'on {"picture":"system"}\n')

    def test_leaves_every_other_state_alone(self):
        for status in ({"state": "on"}, {"state": "trial"}, {"stopped": "crash"}, {"available": False},
                       {"leaving": True}):
            self.assertEqual(self.run_it(**status), "", status)
        self.assertEqual(self.run_it(booted=False), "")

    def test_the_look_is_one_fedora_glass_takes(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("lg", REPO / "vendor/fedora-glass/fedoraglass/login_glass.py")
        lg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lg)
        self.assertEqual(lg.parse_values('{"picture":"system"}')["picture"], "system")

    def test_only_at_the_first_install(self):
        script = "login-glass-first-install.sh"
        spec = (REPO / "packaging/elite.spec").read_text()
        self.assertIn("if [ $1 -eq 1 ]; then : > /run/elite-first-install", spec)
        deb = (REPO / "packaging/deb/postinst").read_text()
        self.assertIn('if [ -z "${2:-}" ] || [ -e /var/lib/elite/removed ] '
                      '|| [ -e "$removed_mark" ]; then first=yes; fi\n', deb)
        self.assertIn('if [ -n "$first" ]; then\n        /usr/share/elite/' + script, deb)
        arch = (REPO / "packaging/arch/elite.install").read_text()
        self.assertIn(script, arch.split("post_install()")[1].split("post_upgrade()")[0])
        self.assertNotIn(script, arch.split("post_upgrade()")[1])


class TurnOn(unittest.TestCase):
    """turn_on() against stand-ins for glass_login_on.py: what it prints and how it exits."""

    def setUp(self):
        self.root = fresh_dirs()

    def turn_on(self, out: str, code: int = 0, timeout: float = 30):
        script = self.root / "turn-on.py"
        lines = ["import sys, time", 'print("Qt chatter on stdout")', out, f"sys.exit({code})", ""]
        script.write_text("\n".join(lines))
        with mock.patch.object(loginglass, "TURN_ON", script):
            return loginglass.turn_on(code=self.root, python=sys.executable, timeout=timeout)

    def answer(self, **kw):
        return f"print({json.dumps(json.dumps(kw))}, flush=True)"         # as glass_login_on.py answers

    def test_on_trial(self):
        note = "The glass login screen is on trial. Log in once after your next restart and it stays on."
        res = self.turn_on(self.answer(ran=True, state="trial", note=note, failed=False))
        self.assertEqual((res.ok, res.state, res.message, res.fallback), (True, "trial", note, False))
        self.assertEqual(State().load().login_glass["done"], "turned-on")

    def test_already_on(self):
        res = self.turn_on(self.answer(ran=False, state="on", note="On"), code=3)
        self.assertEqual((res.ok, res.message), (True, "The glass login screen is already on."))

    def test_password_not_given(self):
        res = self.turn_on(self.answer(ran=True, state="off", note="Not changed: the password wasn't given.",
                                       failed=False))
        self.assertEqual((res.ok, res.message, res.fallback, res.failed),
                         (False, "Not changed: the password wasn't given.", False, False))
        self.assertNotIn("done", State().load().login_glass)

    def test_not_available(self):
        why = "Not available: GDM is not your login screen"
        res = self.turn_on(self.answer(ran=False, state="unavailable", note=why), code=3)
        self.assertEqual((res.ok, res.fallback, res.failed), (False, False, True))
        self.assertIn("GDM", res.message)

    def test_fedora_glass_code_unusable(self):
        for out, code in ((self.answer(error="ModuleNotFoundError: No module named 'PySide6'"), 2),
                          ("print('not json')", 0), ("raise SystemExit(1)", 1), (self.answer(state="on"), 0)):
            res = self.turn_on(out, code)
            self.assertEqual((res.ok, res.fallback), (False, True), out)
            self.assertIn("Turn on glass login screen", res.message)

    def test_a_crash_after_the_answer_still_counts(self):
        res = self.turn_on(self.answer(ran=True, state="trial", note="On trial.", failed=False) +
                           "\nimport os, signal\nos.kill(os.getpid(), signal.SIGSEGV)")
        self.assertEqual((res.ok, res.state), (True, "trial"))

    def test_nobody_answers_the_password_prompt(self):
        started = time.monotonic()
        res = self.turn_on("time.sleep(60)", timeout=0.5)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual((res.ok, res.fallback), (False, False))
        self.assertIn("password prompt", res.message)


class FakeBackend:
    """Stands in for Fedora Glass's Backend: the names glass_login_on uses, nothing more."""

    def __init__(self, state="off", can=True, busy_steps=3, after="trial"):
        self.glassLoginState, self.glassLoginCanTurnOn = state, can
        self.glassLoginStatus = {"off": "Off", "on": "On"}.get(state, "Not available: no GDM")
        self.loginGlassNote, self.loginGlassFailed = "", False
        self.busy_steps, self.after, self.calls = busy_steps, after, []

    def waitLoginGlass(self):
        self.calls.append("wait")
        return True

    def turnOnGlassLogin(self):
        self.calls.append("on")
        self.glassLoginState = "busy"

    def pump(self):
        self.busy_steps -= 1
        if self.busy_steps == 0:
            self.glassLoginState = self.after
            self.loginGlassNote = "The glass login screen is on trial."


class GlassLoginOn(unittest.TestCase):
    def test_turns_it_on_like_the_button(self):
        b = FakeBackend()
        self.assertEqual(glass_login_on.run(b, b.pump),
                         (0, {"ran": True, "state": "trial", "note": "The glass login screen is on trial.",
                              "failed": False}))
        self.assertEqual(b.calls, ["wait", "on"])

    def test_nothing_to_do(self):
        for b in (FakeBackend(state="on"), FakeBackend(can=False, state="unavailable")):
            code, out = glass_login_on.run(b, b.pump)
            self.assertEqual((code, out["ran"], out["state"]), (3, False, b.glassLoginState))
            self.assertNotIn("on", b.calls)

    def test_gives_up_waiting(self):
        b = FakeBackend(busy_steps=10**9)
        ticks = iter(range(10**6))
        code, out = glass_login_on.run(b, b.pump, wait=5, clock=lambda: next(ticks))
        self.assertEqual((code, out["state"]), (0, "busy"))

    def test_says_when_fedora_glass_code_cant_be_used(self):
        for where in ("relative/path", str(fresh_dirs())):      # no Fedora Glass there (nor PySide6, in CI)
            p = subprocess.run([sys.executable, "-I", "-B", glass_login_on.__file__, where], capture_output=True,
                               text=True, timeout=60, check=False)
            self.assertEqual(p.returncode, 2)
            self.assertIn("error", json.loads(p.stdout.splitlines()[-1]))


class FedoraGlassContract(unittest.TestCase):
    """The bundled Fedora Glass still has what Elite uses: a newer one that renamed any of it fails here,
    before it ships."""

    FG = REPO / "vendor" / "fedora-glass"

    def test_backend_names(self):
        tree = ast.parse((self.FG / "fedoraglass/gui/backend.py").read_text())
        backend = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Backend")
        names = {n.name for n in backend.body if isinstance(n, ast.FunctionDef)}
        for name in ("waitLoginGlass", "glassLoginState", "glassLoginCanTurnOn", "glassLoginStatus",
                     "turnOnGlassLogin", "loginGlassNote", "loginGlassFailed"):
            self.assertIn(name, names)
        init = next(n for n in backend.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
        self.assertTrue({"start", "parent"} <= {a.arg for a in init.args.kwonlyargs})
        self.assertIn(f'GLASS_LOGIN = Path("{REAL_HELPER}")', (self.FG / "fedoraglass/gui/backend.py").read_text())

    def test_where_it_installs(self):
        tree = (self.FG / "packaging/install-tree.sh").read_text()
        self.assertIn(f'cp -r "$src/fedoraglass" "$dest{loginglass.FEDORA_GLASS_CODE}/"', tree)
        self.assertIn(f'"$dest{REAL_HELPER}"', tree)
        self.assertIn('"lock"', (self.FG / "fedoraglass/gui/app.py").read_text())

    def test_why_this_exists(self):
        # The Arch package's removal turns the glass login screen off; if that ever changes, so can this.
        arch = (self.FG / "packaging/arch/fedora-glass.install").read_text()
        self.assertIn("/usr/libexec/fedora-glass-login off", arch)


class Command(unittest.TestCase):
    def setUp(self):
        fresh_dirs()

    def run_cli(self, *argv):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_nothing_to_do(self):
        self.assertEqual(self.run_cli("login-glass"), (0, "Nothing to do: Elite has no reminder about the glass "
                                                          "login screen.\n", ""))
        self.assertEqual(json.loads(self.run_cli("login-glass", "--json")[1]), None)

    def test_due(self):
        with mock.patch.object(loginglass, "due", return_value=loginglass.Reminder(SYU, False)):
            code, out, _ = self.run_cli("login-glass")
        self.assertEqual(code, 0)
        self.assertIn("If you had it on, switching to Elite turned it off.", out)
        self.assertIn("elite login-glass --on", out)

    def test_on(self):
        ok = loginglass.TurnOnResult(True, "trial", "The glass login screen is on trial.")
        with mock.patch.object(loginglass, "turn_on", return_value=ok):
            self.assertEqual(self.run_cli("login-glass", "--on")[:2],
                             (0, "Turning on the glass login screen with Fedora Glass. It asks for your password.\n"
                                 "The glass login screen is on trial.\n"))
        no = loginglass.TurnOnResult(False, "off", "Not changed: the password wasn't given.")
        with mock.patch.object(loginglass, "turn_on", return_value=no):
            code, _, err = self.run_cli("login-glass", "--on")
        self.assertEqual((code, err), (1, "Not changed: the password wasn't given.\n"))

    def test_dismiss(self):
        self.assertEqual(self.run_cli("login-glass", "--dismiss")[0], 0)
        self.assertEqual(State().load().login_glass["done"], "dismissed")

    def test_setup_at_login_reminds_once(self):
        from elite import setup
        with mock.patch.object(setup, "run_setup", return_value=setup.SetupReport()), \
                mock.patch.object(loginglass, "notify", return_value=True) as notify:
            self.run_cli("setup")
            self.run_cli("setup", "--undo")
        self.assertEqual(notify.call_count, 1)


if __name__ == "__main__":
    unittest.main()
