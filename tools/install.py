#!/usr/bin/env python3
"""Install Elite's core into a staging root (DESTDIR), the same way on every distribution.

  python3 -I tools/install.py --destdir ROOT --prefix /usr --shell 51

Installs:
  <prefix>/bin/elite                          the command
  <prefix>/share/elite/lib/elite/             the core library (with _version.py)
  <prefix>/share/elite/registry.json          every module's manifest, for this GNOME major
  <prefix>/share/elite/modules/<id>/          files manifests refer to: icon, defaults.ini, default files
and, when the control app provides app/install.py, calls its install(destdir, prefix).

Extensions, schemas, the defaults override, the autostart entry and docs are installed by packaging/.
Needs only the Python standard library.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from elite import SUPPORTED_SHELLS  # noqa: E402
from elite.registry import RegistryError, build_registry  # noqa: E402

LAUNCHER = """#!/usr/bin/python3 -IB
# Elite command. -I: ignore PYTHONPATH, user site-packages and the current folder. -B: write no .pyc files
# into /usr when root runs it, so removing the package leaves nothing behind.
import sys

sys.path.insert(0, {lib!r})
from elite.cli import main

sys.exit(main())
"""


def _dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o755)
    return path


def _copy(src: Path, dest: Path, mode: int = 0o644) -> None:
    _dir(dest.parent)
    shutil.copyfile(src, dest)
    os.chmod(dest, mode)


def _write(dest: Path, text: str, mode: int = 0o644) -> None:
    _dir(dest.parent)
    dest.write_text(text, encoding="utf-8")
    os.chmod(dest, mode)


def _under(destdir: Path, absolute: str) -> Path:
    return destdir / absolute.lstrip("/")


def install(destdir: Path, prefix: str, shell: str, modules: Path, version: str) -> list[Path]:
    if prefix.rstrip("/") != "/usr":
        # The library, GNOME Shell and the system units look for Elite under /usr only (registry.py's
        # INSTALLED_REGISTRY, /usr/share/gnome-shell/extensions): any other prefix installs a broken Elite.
        raise SystemExit("--prefix must be /usr: Elite looks for its files there")
    share = f"{prefix.rstrip('/')}/share/elite"
    lib = f"{share}/lib"
    written: list[Path] = []

    # 1. the library
    src_pkg = ROOT / "core" / "elite"
    for py in sorted(src_pkg.glob("*.py")):
        if py.name == "_version.py":
            continue
        dest = _under(destdir, f"{lib}/elite/{py.name}")
        _copy(py, dest)
        written.append(dest)
    dest = _under(destdir, f"{lib}/elite/_version.py")
    _write(dest, f'VERSION = {version!r}\n')
    written.append(dest)

    # 2. the command
    dest = _under(destdir, f"{prefix.rstrip('/')}/bin/elite")
    _write(dest, LAUNCHER.format(lib=lib), 0o755)
    written.append(dest)

    # 3. the registry, and the files manifests refer to
    reg = build_registry(modules, shell, module_dir_prefix=Path(f"{share}/modules"), elite_version=version)
    dest = _under(destdir, f"{share}/registry.json")
    _write(dest, json.dumps(reg, indent=2, ensure_ascii=False) + "\n")
    written.append(dest)
    for m in reg["modules"]:
        src_dir = modules / m["id"]
        rels = []
        icon = m.get("icon", "")
        if icon.endswith((".svg", ".png")):
            rels.append(icon)
        d = m.get("defaults") or {}
        if d.get("dconf"):
            rels.append(d["dconf"])
        rels += [f["src"] for f in d.get("files") or ()]
        for rel in rels:
            dest = _under(destdir, f"{share}/modules/{m['id']}/{rel}")
            _copy(src_dir / rel, dest)
            written.append(dest)

    # 4. the control app, if it brings its own installer
    app_installer = ROOT / "app" / "install.py"
    if app_installer.is_file():
        spec = importlib.util.spec_from_file_location("elite_app_install", app_installer)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.install(destdir, prefix)

    # Folders under share/elite are created by us; make sure all of them are 0755.
    for path in _under(destdir, share).rglob("*"):
        if path.is_dir():
            os.chmod(path, 0o755)
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Install Elite's core into a staging root.")
    ap.add_argument("--destdir", type=Path, required=True, help="staging root (DESTDIR)")
    ap.add_argument("--prefix", default="/usr", help="installation prefix (only /usr is supported)")
    ap.add_argument("--shell", required=True, help="GNOME major the package is built for, e.g. 51")
    ap.add_argument("--modules", type=Path, default=ROOT / "modules", help=argparse.SUPPRESS)
    ap.add_argument("--allow-unsupported-shell", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.shell not in SUPPORTED_SHELLS and not args.allow_unsupported_shell:
        ap.error(f"GNOME {args.shell} is not supported (supported: {', '.join(SUPPORTED_SHELLS)})")
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    try:
        written = install(args.destdir.resolve(), args.prefix, args.shell, args.modules, version)
    except RegistryError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"Installed Elite {version} core for GNOME {args.shell}: {len(written)} files under {args.destdir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
