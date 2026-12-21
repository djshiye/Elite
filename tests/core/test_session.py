"""What runs at login leaves GDM's login screen alone (elite.session)."""

import contextlib
import io
import unittest
from unittest import mock

from helpers import REPO  # noqa: F401  (environment first)

from elite import cli, session


class LoginScreen(unittest.TestCase):
    def test_who_is_a_person(self):
        for uid in (0, 1000, 59999, 60100, 70000, 1234567890):
            self.assertFalse(session.is_login_screen(uid, {}), uid)
        for uid in (42, 120, 999, 60578, 60705, 61184, 65534):
            self.assertTrue(session.is_login_screen(uid, {}), uid)
        self.assertTrue(session.is_login_screen(1000, {"XDG_SESSION_CLASS": "greeter"}))
        self.assertFalse(session.is_login_screen(1000, {"XDG_SESSION_CLASS": "user"}))

    def test_the_login_commands_do_nothing_there(self):
        with mock.patch.object(session, "is_login_screen", return_value=True), \
                mock.patch.object(cli, "_manager", side_effect=AssertionError("it looked")), \
                mock.patch("elite.setup.run_setup", side_effect=AssertionError("it set up")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["setup"]), 0)
            self.assertEqual(cli.main(["takeover", "--login"]), 0)
