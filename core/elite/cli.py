"""The `elite` command: a thin wrapper over the library, with --json output for scripts and the app."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import SUPPORTED_SHELLS, __version__

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2

_STATE_WORDS = {
    "active": "On",
    "inactive": "Off",
    "error": "Failed to start",
    "out-of-date": "Needs an Elite update",
    "starting": "Starting",
    "stopping": "Stopping",
    "waiting-for-login": "On at next login",
    "not-installed": "Missing",
    "unknown": "",
}


class _Style:
    def __init__(self, stream):
        self.on = stream.isatty() and not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"

    def _w(self, code, s):
        return f"\033[{code}m{s}\033[0m" if self.on else s

    def bold(self, s): return self._w("1", s)
    def dim(self, s): return self._w("2", s)
    def green(self, s): return self._w("32", s)
    def yellow(self, s): return self._w("33", s)
    def red(self, s): return self._w("31", s)


def _print_json(obj) -> None:
    json.dump(obj, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


def _manager():
    from .modules import Manager
    return Manager()


def _state(s) -> str:
    """One that failed waits for a new login as soon as another version of it is installed."""
    return "waiting-for-login" if s.needs_relogin and s.state in ("error", "out-of-date") else s.state


def _state_word(s) -> str:
    if s.state == "unknown":
        return "On" if s.enabled else "Off"
    return _STATE_WORDS.get(_state(s), s.state)


def _mark(s, st: _Style) -> str:
    if _state(s) in ("error", "not-installed"):
        return st.red("✕")
    if _state(s) == "out-of-date" or s.shadowed or s.clashing:
        return st.yellow("!")
    if s.enabled:
        return st.green("●")
    return st.dim("○")


def _table(statuses, st: _Style) -> list[str]:
    name_w = max((len(s.name) for s in statuses), default=10)
    word_w = max((len(_state_word(s)) for s in statuses), default=3)
    lines = []
    for s in statuses:
        word = _state_word(s)
        lines.append(f"  {_mark(s, st)}  {s.name.ljust(name_w)}   {word.ljust(word_w)}   {st.dim(s.installed_version)}")
    return lines


def _header(mgr, st: _Style) -> str:
    gnome = ""
    try:
        if mgr.shell.available():
            gnome = f" · GNOME {mgr.shell.shell_version()}"
        else:
            gnome = " · GNOME Shell not running"
    except Exception:  # noqa: BLE001 - the header must never fail the command
        pass
    return st.bold(f"Elite {__version__}") + st.dim(gnome)


# -- commands ---------------------------------------------------------------------------------------------

def cmd_list(args) -> int:
    mgr = _manager()
    statuses = mgr.statuses()
    if args.json:
        _print_json({"elite_version": __version__, "shell_major": mgr.registry.shell_major,
                     "shell_running": mgr._shell_up(), "modules": [s.to_dict() for s in statuses]})
        return EXIT_OK
    st = _Style(sys.stdout)
    print(_header(mgr, st))
    print()
    print("\n".join(_table(statuses, st)))
    return EXIT_OK


def cmd_status(args) -> int:
    mgr = _manager()
    statuses = mgr.statuses()
    issues = mgr.health(statuses)
    attention = [i for i in issues if i.severity in ("error", "warning")]
    if args.json:
        _print_json({"elite_version": __version__, "shell_major": mgr.registry.shell_major,
                     "shell_running": mgr._shell_up(), "modules": [s.to_dict() for s in statuses],
                     "issues": [i.to_dict() for i in issues]})
        return EXIT_FAIL if attention else EXIT_OK
    st = _Style(sys.stdout)
    print(_header(mgr, st))
    print()
    print("\n".join(_table(statuses, st)))
    print()
    if not issues:
        print(st.green("Everything looks good."))
    for i in issues:
        mark = {"error": st.red("✕"), "warning": st.yellow("!"), "info": st.dim("i")}[i.severity]
        print(f"  {mark}  {i.message}")
    return EXIT_FAIL if attention else EXIT_OK


def _change(args, action: str) -> int:
    from .modules import ModuleError
    mgr = _manager()
    results, errors = [], []
    from .services import ServiceError
    from .shell import ShellError
    for mid in args.modules:
        try:
            results.append(getattr(mgr, action)(mid))
        except (ModuleError, ShellError, ServiceError) as e:
            # Each module on its own: one that can't change never hides what the others did.
            errors.append({"module_id": mid, "message": str(e)})
    if args.json:
        _print_json({"results": [r.to_dict() for r in results], "errors": errors})
    else:
        st = _Style(sys.stdout)
        for r in results:
            for msg in r.messages:
                print(msg)
        if any(r.needs_relogin for r in results):
            print(st.dim("Log out and back in to finish."))
        for e in errors:
            print(st.red(e["message"]), file=sys.stderr)
    return EXIT_FAIL if errors else EXIT_OK


def cmd_enable(args) -> int:
    return _change(args, "enable")


def cmd_disable(args) -> int:
    return _change(args, "disable")


def cmd_settings(args) -> int:
    from .modules import ModuleError
    mgr = _manager()
    try:
        mgr.open_settings(args.module, parent_window=args.parent_window or "")
    except ModuleError as e:
        return _fail(args, str(e))
    if args.json:
        _print_json({"ok": True})
    return EXIT_OK


def cmd_reset(args) -> int:
    from .modules import ModuleError
    mgr = _manager()
    try:
        m = mgr.module(args.module)
    except ModuleError as e:
        return _fail(args, str(e))
    if not args.yes:
        if not sys.stdin.isatty():
            return _fail(args, "Add --yes to reset without being asked.", EXIT_USAGE)
        what = f"{m.name}'s settings" + (" and settings files" if args.files else "")
        # The question goes to stderr, so `--json` output on stdout stays one JSON document.
        print(f"Reset {what} to Elite's defaults? [y/N] ", end="", file=sys.stderr, flush=True)
        try:
            answer = sys.stdin.readline().strip().lower()
        except KeyboardInterrupt:
            answer = ""
        if not answer:
            print(file=sys.stderr)
        if answer not in ("y", "yes"):
            print("Nothing changed.")
            return EXIT_OK
    try:
        res = mgr.reset(args.module, files=args.files)
    except ModuleError as e:
        return _fail(args, str(e))
    if args.json:
        _print_json(res.to_dict())
    else:
        print("\n".join(res.messages))
    return EXIT_OK


def cmd_remove_user_copy(args) -> int:
    from .modules import ModuleError
    mgr = _manager()
    try:
        res = mgr.remove_user_copy(args.module)
    except ModuleError as e:
        return _fail(args, str(e))
    if args.json:
        _print_json(res.to_dict())
    else:
        print("\n".join(res.messages))
    return EXIT_OK


def cmd_takeover(args) -> int:
    from . import session, takeover
    if args.login and session.is_login_screen():
        return EXIT_OK
    from .registry import RegistryError
    try:
        mgr = _manager()
        reg, path = mgr.registry, mgr.state_path
        if args.restore or args.use_elite:
            fn = takeover.restore if args.restore else takeover.use_elite
            messages = fn(args.restore or args.use_elite, reg, state_path=path)
            if args.restore:
                messages.append(f"To use Elite's copy again: elite takeover --use-elite {args.restore}")
            if args.json:
                _print_json({"ok": True, "messages": messages})
            else:
                print("\n".join(messages))
            return EXIT_OK
        if args.seen:
            takeover.mark_seen(state_path=path)
            return EXIT_OK
        if args.check or args.list:
            found = takeover.separate_copies(reg, state_path=path) if args.check else takeover.records(state_path=path)
            if args.json:
                _print_json(found)
            elif args.check:
                print("\n".join(f"{c['name']} {c['version'] or ''}: {c['path']}" for c in found)
                      or "No separate copies of Elite's modules in your home folder.")
            else:
                lines = [f"{e['at']}  {mid}: {e['from']} -> {e['backup']}"
                         + ("  (put back)" if e.get("restored_at") else "")
                         for mid, entries in found.items() for e in entries]
                print("\n".join(lines) or "Elite hasn't taken over any separate copies.")
            return EXIT_OK
        from . import succession
        handed = succession.at_login(mgr)       # first: the modules that took over from an earlier Elite's
        report = takeover.take_over(reg, state_path=path)
        back = takeover.bring_back(reg, state_path=path)
        if args.login:
            _keep_versions(mgr, "at_login")     # before GNOME Shell puts the updates it downloaded in place
        report.brought_back = back.brought_back
        report.errors += handed + back.errors
    except takeover.TakeoverError as e:
        return _fail(args, str(e))
    except (OSError, ValueError, RegistryError) as e:
        # At login this must never hold anything up: the copy simply stays in use until next time.
        if args.login:
            print(f"elite takeover: {e}", file=sys.stderr)
            return EXIT_OK
        raise
    if args.json:
        _print_json(report.to_dict())
    else:
        for m in report.moved:
            print(f"{m.name}: moved your separate copy{(' ' + m.version) if m.version else ''} to {m.backup}; "
                  f"Elite's {m.elite_version or ''} is used from now on.".replace("  ", " "))
        for b in report.brought_back:
            print(f"{b['name']}: put your own copy{(' ' + b['version']) if b['version'] else ''} back.")
        for e in report.errors:
            print(e["error"], file=sys.stderr)
        if report.needs_relogin and not args.login:
            print("Log out and back in to finish.")
    return EXIT_OK if (report.ok or args.login) else EXIT_FAIL


def _keep_versions(mgr, *steps: str) -> None:
    """So an update can be undone (undo.py): which version of each module is here ("note"), a copy of those GNOME
    would throw away ("at_login"), and word of an update that broke one ("notify"). Whatever goes wrong in here,
    the login goes on."""
    try:
        from . import undo
        for step in steps:
            if step == "notify":
                undo.notify(mgr)
            else:
                getattr(undo, step)(mgr.registry, mgr.state_path)
    except Exception as e:  # noqa: BLE001
        print(f"elite: couldn't note the modules' versions: {type(e).__name__}: {e}", file=sys.stderr)


def cmd_setup(args) -> int:
    from . import session, setup
    if session.is_login_screen():
        return EXIT_OK              # the autostart entry starts in GDM's session too
    if args.module:
        mgr = _manager()
        unknown = [mid for mid in args.module if mid not in mgr.registry.ids()]
        if unknown:
            return _fail(args, f"There is no module called “{unknown[0]}”. Modules: "
                               f"{', '.join(mgr.registry.ids())}.", EXIT_USAGE)
    if args.leave:
        report = setup.leave(ask=_ask_remove if sys.stdin.isatty() and not args.json else None)
    elif args.undo:
        report = setup.undo()
    else:
        _hand_over(args)                        # where the step before GNOME Shell didn't run
        report = setup.run_setup(force=args.force, only=args.module or None)
        if not args.module:
            _remove_replaced(args)
    if args.json:
        _print_json(report.to_dict())
    else:
        st = _Style(sys.stdout)
        if not report.modules:
            print("Elite is already set up.")
        for m in report.modules:
            for msg in m.messages:
                print(msg)
            for err in m.errors:
                print(st.red(f"{m.module_id}: {err}"), file=sys.stderr)
        if report.needs_relogin:
            print(st.dim("Log out and back in to finish."))
        if not args.undo and not args.leave:
            _announce_takeover()
            _announce_login_glass()
            _keep_versions(_manager(), "note", "notify")
    return EXIT_OK if report.ok else EXIT_FAIL


def _ask_remove(names: list[str]) -> bool:
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    try:
        answer = input(f"{listed} came from extensions.gnome.org. Remove {'it' if len(names) == 1 else 'them'} too? "
                       "Say no if you had them before Elite. [Y/n] ")
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer.strip().lower() in ("", "y", "yes")


def _hand_over(args) -> None:
    """Only at login or for everything: `--module` asks for that one alone, and turning it on does it (modules.py)."""
    from . import succession
    from .modules import ModuleError
    from .registry import RegistryError
    from .shell import ShellError
    if args.module:
        return
    try:
        succession.hand_over_all(_manager())
    except (OSError, ValueError, RegistryError, ModuleError, ShellError) as e:
        print(f"elite setup: {e}", file=sys.stderr)


def _remove_replaced(args) -> None:
    """What the person switched away from goes for good, once the module that took over runs."""
    from . import succession
    from .registry import RegistryError
    from .shell import ShellError
    try:
        gone, errors = succession.remove_copies(_manager())
    except (OSError, ValueError, RegistryError, ShellError) as e:
        gone, errors = [], [{"error": str(e)}]
    if gone and not args.json:
        print(f"Removed for good: {', '.join(gone)}.")
    for e in errors:
        print(f"elite setup: {e['error']}", file=sys.stderr)


def _announce_takeover() -> None:
    """At login (`elite setup` runs from autostart), say once if Elite took over copies the person had."""
    from . import succession, takeover
    from .registry import RegistryError
    try:
        mgr = _manager()
        succession.notify(mgr)
        takeover.notify(mgr.registry, state_path=mgr.state_path)
    except (OSError, ValueError, RegistryError) as e:
        print(f"elite setup: couldn't check what Elite took over: {e}", file=sys.stderr)


def _announce_login_glass() -> None:
    """At login, once each time: the glass login screen is off, and the person may not know (loginglass.py)."""
    from . import loginglass
    try:
        loginglass.notify()
    except (OSError, ValueError) as e:
        print(f"elite setup: couldn't check the glass login screen: {e}", file=sys.stderr)


def cmd_login_glass(args) -> int:
    from . import loginglass
    if args.dismiss:
        loginglass.dismiss()
        if args.json:
            _print_json({"ok": True})
        else:
            print("Elite won't remind you about the glass login screen again. Everglass's Lock page can turn "
                  "it on any time.")
        return EXIT_OK
    if args.on:
        if not args.json:
            print("Turning on the glass login screen with Everglass. It asks for your password.", flush=True)
        res = loginglass.turn_on()
        if args.json:
            _print_json(res.to_dict())
        else:
            print(res.message, file=sys.stdout if res.ok else sys.stderr)
        return EXIT_OK if res.ok else EXIT_FAIL
    r = loginglass.due()
    if args.json:
        _print_json(r.to_dict() if r else None)
    elif r:
        print(f"The glass login screen is off. {r.why}\n"
              "To turn it on: elite login-glass --on\nTo stop this reminder: elite login-glass --dismiss")
    else:
        print("Nothing to do: Elite has no reminder about the glass login screen.")
    return EXIT_OK


def cmd_repair(args) -> int:
    from . import repair
    mgr = _manager()
    found = repair.diagnose(mgr)
    if args.report:
        print(repair.text_report(mgr, found), end="")
        return EXIT_OK
    fixable = [f for f in found if f.action == repair.FIX]
    if args.check or not fixable:
        if args.json:
            _print_json({"findings": [f.to_dict() for f in found]})
        elif not found:
            print(_Style(sys.stdout).green("Nothing to fix. Everything looks good."))
        else:
            _print_findings(found)
        # As `elite status`: a failure code while something needs fixing (waiting for a login is no failure).
        return EXIT_FAIL if any(f.action != repair.LOGIN for f in found) else EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty():
            return _fail(args, "Add --yes to repair without being asked, or --check to only look.", EXIT_USAGE)
        _print_findings(found, sys.stderr)
        n = len(fixable)
        print(f"Fix {'this' if n == 1 else f'these {n} things'} now? [y/N] ", end="", file=sys.stderr, flush=True)
        if sys.stdin.readline().strip().lower() not in ("y", "yes"):
            print("Nothing changed.")
            return EXIT_OK
    report = repair.repair(mgr, keys=[f.key for f in fixable])
    if args.json:
        _print_json(report.to_dict())
        return EXIT_OK if report.ok else EXIT_FAIL
    st = _Style(sys.stdout)
    for r in report.results:
        print(f"  {st.green('✓') if r.ok else st.dim('–') if r.declined else st.red('✕')}  {r.message}")
    left = [f for f in report.remaining if f.action == repair.MANUAL]
    if left:
        print()
        _print_findings(left)
    if report.needs_relogin:
        print(st.dim("Log out and back in to finish."))
    return EXIT_OK if report.ok else EXIT_FAIL


def _print_findings(found, stream=None) -> None:
    out = stream or sys.stdout
    st = _Style(out)
    for f in found:
        print(f"  {st.yellow('!')}  {st.bold(f.title)}\n     {f.detail}", file=out)
        if f.command:
            print(f"     {f.command}", file=out)


def cmd_update(args) -> int:
    from . import updates
    try:
        info = updates.check() if args.check else updates.apply()
    except updates.Cancelled as e:
        return _fail(args, f"{e} Nothing was changed.")
    except updates.UpdateError as e:
        return _fail(args, f"The update didn't finish: {e}")
    if args.json:
        _print_json(info.to_dict())
    else:
        print(info.message)
        if info.command and info.method != "packagekit" and not args.check:
            print(f"  {info.command}")
        if info.warning:
            print(info.warning)
    return EXIT_OK


def _undo_lines(u) -> list[str]:
    """One module's version, and what can be done about it."""
    head = f"{u.name} {u.installed}".strip()
    if u.updated_at:
        head += f", updated from {u.updated_from or 'the version before'}"
    if u.skipping:
        head += f", {u.skips or 'a newer version'} is skipped"
    lines = [head]
    if u.target:
        lines.append(f"  elite undo {u.id}: go back to {u.back_to or 'the version before'}")
    if u.skipping:
        lines.append(f"  elite undo --newest {u.id}: use {u.newer or u.skips or 'the newest version'}")
    return lines


def cmd_undo(args) -> int:
    from . import undo
    from .modules import ModuleError
    mgr = _manager()
    module = args.module or args.newest
    try:
        if module is None:
            _keep_versions(mgr, "note")
            found = undo.look(mgr.registry, state_path=mgr.state_path, gnome=undo.running_gnome(mgr))
            if args.json:
                _print_json([u.to_dict() for u in found])
            else:
                lines = [line for u in found if u.target or u.skipping for line in _undo_lines(u)]
                print("\n".join(lines) or "Elite can’t see an earlier version of any module to go back to.")
            return EXIT_OK
        done = (undo.use_newest if args.newest else undo.go_back)(mgr, module)
    except undo.Declined as e:
        return _fail(args, str(e))
    except (undo.UndoError, ModuleError) as e:
        if getattr(e, "detail", "") and not args.json:
            print(e.detail, file=sys.stderr)
        return _fail(args, str(e))
    if args.json:
        _print_json({"ok": True, "message": str(done), "version": done.version, "needs_login": done.needs_login})
    else:
        print(done)
    return EXIT_OK


def cmd_version(args) -> int:
    from .registry import RegistryError, load
    shell_version = None
    try:
        from .shell import ShellExtensions
        sh = ShellExtensions()
        if sh.available():
            shell_version = sh.shell_version()
    except Exception:  # noqa: BLE001 - version must always print
        pass
    try:
        built_for = load().shell_major
    except RegistryError:
        built_for = None
    if args.json:
        _print_json({"elite_version": __version__, "shell_version": shell_version,
                     "built_for_shell": built_for, "supported_shells": list(SUPPORTED_SHELLS)})
    else:
        print(f"Elite {__version__}")
        print(f"GNOME Shell {shell_version or 'not running'}")
        if built_for:
            print(f"Built for GNOME {built_for}")
    return EXIT_OK


def _fail(args, message: str, code: int = EXIT_FAIL) -> int:
    if getattr(args, "json", False):
        _print_json({"ok": False, "error": message})
    else:
        print(message, file=sys.stderr)
    return code


# -- parser -----------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")

    p = argparse.ArgumentParser(prog="elite", description="Manage the Elite desktop modules.")
    p.add_argument("--version", action="version", version=f"Elite {__version__}")
    sub = p.add_subparsers(dest="command", metavar="command")

    sp = sub.add_parser("list", parents=[common], help="show every module and whether it is on")
    sp.set_defaults(func=cmd_list)
    sp = sub.add_parser("status", parents=[common], help="check that everything works")
    sp.set_defaults(func=cmd_status)
    sp = sub.add_parser("enable", parents=[common], help="turn modules on")
    sp.add_argument("modules", nargs="+", metavar="module")
    sp.set_defaults(func=cmd_enable)
    sp = sub.add_parser("disable", parents=[common], help="turn modules off")
    sp.add_argument("modules", nargs="+", metavar="module")
    sp.set_defaults(func=cmd_disable)
    sp = sub.add_parser("settings", parents=[common], help="open a module's settings")
    sp.add_argument("module")
    sp.add_argument("--parent-window", help=argparse.SUPPRESS)
    sp.set_defaults(func=cmd_settings)
    sp = sub.add_parser("reset", parents=[common], help="put a module back to Elite's settings")
    sp.add_argument("module")
    sp.add_argument("--files", action="store_true", help="also restore its settings files (keeps a backup)")
    sp.add_argument("--yes", "-y", action="store_true", help="don't ask")
    sp.set_defaults(func=cmd_reset)
    sp = sub.add_parser("remove-user-copy", parents=[common],
                        help="use Elite's copy: move a separate copy of a module in your home folder to the "
                             "backup")
    sp.add_argument("module")
    sp.set_defaults(func=cmd_remove_user_copy)
    sp = sub.add_parser("takeover", parents=[common],
                        help="use Elite's copy of its modules: move separate copies in your home folder "
                             "to a backup (runs by itself at login)")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--login", action="store_true", help="the login run, before GNOME Shell starts (never fails)")
    g.add_argument("--check", action="store_true", help="only list separate copies, change nothing")
    g.add_argument("--list", action="store_true", help="show what Elite took over and where the backups are")
    g.add_argument("--restore", metavar="module", help="bring your own copy back, and keep it")
    g.add_argument("--use-elite", metavar="module", help="go back to Elite's copy (from the next login)")
    g.add_argument("--seen", action="store_true", help=argparse.SUPPRESS)
    sp.set_defaults(func=cmd_takeover)
    sp = sub.add_parser("login-glass", parents=[common],
                        help="on Arch, after the switch from the fedora-glass package: turn the glass login "
                             "screen back on")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--on", action="store_true", help="turn it on with Everglass (asks for your password)")
    g.add_argument("--dismiss", action="store_true", help="don't remind me again")
    sp.set_defaults(func=cmd_login_glass)
    sp = sub.add_parser("setup", parents=[common], help="first-login setup (runs by itself at login)")
    sp.add_argument("--force", action="store_true", help="set modules up again, even ones already done")
    sp.add_argument("--module", action="append", metavar="module", help="only this module (repeatable)")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--undo", action="store_true", help="turn Elite's modules off and restore what they replaced")
    g.add_argument("--leave", action="store_true",
                   help="before you remove Elite: the same, and take away the extensions Elite installed for you")
    sp.set_defaults(func=cmd_setup)
    sp = sub.add_parser("repair", parents=[common], help="find what is broken, and fix it")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="only look, change nothing")
    g.add_argument("--report", action="store_true", help="print a report for a bug report, change nothing")
    sp.add_argument("--yes", "-y", action="store_true", help="don't ask")
    sp.set_defaults(func=cmd_repair)

    sp = sub.add_parser("update", parents=[common], help="update Elite")
    sp.add_argument("--check", action="store_true", help="only check whether an update is available")
    sp.set_defaults(func=cmd_update)
    sp = sub.add_parser("undo", parents=[common],
                        help="undo a module's update: go back to the version before it (without a module: show "
                             "what can be undone)")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("module", nargs="?", help="go back to the earlier version of this module, and skip the newer one")
    g.add_argument("--newest", metavar="module", help="use the newest version again after going back")
    sp.set_defaults(func=cmd_undo)
    sp = sub.add_parser("version", parents=[common], help="show versions")
    sp.set_defaults(func=cmd_version)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_USAGE
    import subprocess

    from .registry import RegistryError
    from .services import ServiceError
    from .shell import ShellError
    try:
        return args.func(args)
    except RegistryError as e:
        return _fail(args, f"Elite's module list can't be read. Reinstall Elite.\n{e}")
    except KeyboardInterrupt:
        return 130
    # Whatever a command didn't expect still ends in a sentence and a failure code, never a traceback.
    except (ShellError, ServiceError) as e:
        return _fail(args, str(e))
    except subprocess.TimeoutExpired as e:
        return _fail(args, f"{e.cmd[0] if e.cmd else 'A helper'} took too long and was stopped.")
    except subprocess.CalledProcessError as e:
        return _fail(args, f"{e.cmd[0] if e.cmd else 'A helper'} failed (exit code {e.returncode}).")
    except OSError as e:
        where = f" ({e.filename})" if e.filename else ""
        return _fail(args, f"{e.strerror or e}{where}")
    except ValueError as e:
        return _fail(args, str(e))


if __name__ == "__main__":
    sys.exit(main())
