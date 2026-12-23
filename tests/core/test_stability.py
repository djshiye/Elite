"""What Elite 1.x promises to scripts (docs/STABILITY.md): commands, options, exit codes and --json fields stay.

A new one may be added here. One that goes or changes its type needs Elite 2.0: don't edit it out of this list."""
import argparse
import dataclasses
import unittest

import helpers  # noqa: F401 - the isolated test environment
from elite import cli, modules, registry, setup, state, updates

COMMANDS = {
    "list": {"--json"},
    "status": {"--json"},
    "enable": {"--json", "modules"},
    "disable": {"--json", "modules"},
    "settings": {"--json", "module"},
    "reset": {"--json", "--files", "--yes", "-y", "module"},
    "remove-user-copy": {"--json", "module"},
    "takeover": {"--json", "--login", "--check", "--list", "--restore", "--use-elite"},
    "login-glass": {"--json", "--on", "--dismiss"},
    "setup": {"--json", "--force", "--module", "--undo", "--leave"},
    "repair": {"--json", "--check", "--report", "--yes", "-y"},
    "update": {"--json", "--check"},
    "undo": {"--json", "--newest", "module"},
    "version": {"--json"},
}
FIELDS = {
    modules.ModuleStatus: {
        "id": "str", "name": "str", "category": "str", "origin": "str", "version": "str", "parts": "tuple[str, ...]",
        "installed": "bool", "enabled": "bool", "state": "str", "error": "str | None", "shadowed": "bool",
        "needs_relogin": "bool", "loaded_version": "str | None", "disk_version": "str | None",
        "release": "str | None", "clashing": "list[str]", "can_change": "bool", "has_settings": "bool"},
    modules.ChangeResult: {
        "module_id": "str", "changed": "bool", "needs_relogin": "bool", "messages": "list[str]"},
    modules.Issue: {"severity": "str", "module_id": "str | None", "code": "str", "message": "str"},
    setup.ModuleSetup: {
        "module_id": "str", "done": "bool", "skipped": "bool", "needs_relogin": "bool", "messages": "list[str]",
        "errors": "list[str]"},
    updates.UpdateInfo: {
        "method": "str", "installed": "str", "update_available": "bool | None", "available": "str | None",
        "command": "str | None", "message": "str", "modules": "list[dict]"},
}


class Promise(unittest.TestCase):
    def test_commands_and_options(self):
        subs = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
        for name, wanted in COMMANDS.items():
            with self.subTest(command=name):
                self.assertIn(name, subs.choices)
                have = set()
                for action in subs.choices[name]._actions:
                    have.update(action.option_strings or [action.dest])
                self.assertLessEqual(wanted, have)

    def test_json_fields(self):
        for cls, wanted in FIELDS.items():
            with self.subTest(what=cls.__name__):
                have = {f.name: f.type for f in dataclasses.fields(cls)}
                self.assertEqual({name: have.get(name) for name in wanted}, wanted)
        self.assertLessEqual({"ok", "needs_relogin", "modules"}, setup.SetupReport().to_dict().keys())

    def test_exit_codes(self):
        self.assertEqual((cli.EXIT_OK, cli.EXIT_FAIL, cli.EXIT_USAGE), (0, 1, 2))

    def test_format_numbers(self):
        self.assertEqual((state.STATE_VERSION, registry.REGISTRY_VERSION, registry.MANIFEST_VERSION), (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
