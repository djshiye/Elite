"""Which backends the app runs on: the core library when it is installed, the app's own otherwise,
or the stand-ins of demo mode (ELITE_DEMO=1)."""

from __future__ import annotations


def real_backends():
    """(shell, updater, modules, problems): the core library when it can be imported, else the app's own."""
    from ..registry import load_modules
    from .core import CoreShell, CoreUpdater, import_core, load_modules_from_core
    core = import_core()
    if core is not None:
        loaded, problems = load_modules_from_core(core)
        if loaded is not None:
            reg, modules = loaded
            return CoreShell(core, reg), CoreUpdater(core), modules, problems
    from .shell import ShellBackend
    from .updates import Updater
    modules, problems = load_modules()
    return ShellBackend(), Updater(), modules, problems


def demo_backends():
    """(shell, updater, modules, problems) on stand-ins that never touch the desktop."""
    from dataclasses import replace

    from ..demo import DemoShell, DemoUpdater, prepare
    from ..registry import load_modules
    prepare()
    modules, problems = load_modules()
    modules = [replace(m, origin="third-party") if DemoShell.is_community(m.id) else m for m in modules]
    return DemoShell(), DemoUpdater(), modules, problems
