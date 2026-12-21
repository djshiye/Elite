#!/usr/bin/env python3
"""Make Elite's vendor override from the defaults.ini of Dino's own modules.

    python3 -I packaging/make-override.py MODULES SCHEMA_DIR OVERRIDE

MODULES     the modules folder (see core/elite/defaults.py for the defaults.ini format)
SCHEMA_DIR  the folder with the modules' *.gschema.xml: the schemas the modules' own packages
            install into /usr/share/glib-2.0/schemas (the build reads them from vendor/)
OVERRIDE    where to write 90_elite.gschema.override

Only modules whose module.json says "origin": "own" are read: their schemas are installed
system-wide by their own packages. A third-party module's schema lives inside each user's copy
of the extension (where GNOME Shell's installer puts it), out of reach of a system override, so
`elite setup` writes those defaults for each user instead.

An override changes a key's default, not the user's value: Elite's settings show up as the
defaults, and "Reset" in any settings page goes back to them. Sections without a fixed-path
schema (Spawn's folders) are left to `elite setup`. Keys the installed schema no longer has are
left out and named on stderr, so a renamed upstream key never breaks the package;
glib-compile-schemas --strict then checks every value against its type.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _defaults_module():
    # Load the one parser elite setup also uses, without importing the elite package (which
    # needs GObject). The file is part of this source tree, not downloaded.
    spec = importlib.util.spec_from_file_location("elite_defaults", HERE.parent / "core/elite/defaults.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def own_defaults(modules: Path) -> list[Path]:
    """The defaults.ini of every module that Dino's own package installs system-wide."""
    found = []
    for ini in sorted(modules.glob("*/defaults.ini")):
        manifest = ini.parent / "module.json"
        origin = json.loads(manifest.read_text(encoding="utf-8")).get("origin") if manifest.is_file() else None
        if origin == "own":
            found.append(ini)
    return found


def read_schemas(folder: Path) -> dict[str, tuple[str, set[str]]]:
    """{path: (schema id, key names)} for every schema with a fixed path."""
    found: dict[str, tuple[str, set[str]]] = {}
    for xml in sorted(folder.glob("*.gschema.xml")):
        # ElementTree resolves no external entities, so a schema cannot pull in other files.
        for s in ET.parse(xml).getroot().iter("schema"):
            if s.get("path"):
                found[s.get("path")] = (s.get("id"), {k.get("name") for k in s.findall("key")})
    return found


def build(defaults: dict[str, dict[str, str]], schemas: dict[str, tuple[str, set[str]]]):
    override: dict[str, dict[str, str]] = {}
    skipped: list[str] = []
    for path, keys in defaults.items():
        if path not in schemas:
            continue                                   # relocatable: elite setup seeds it
        sid, known = schemas[path]
        good = {k: v for k, v in keys.items() if k in known}
        skipped += [f"{sid} {k}" for k in keys if k not in known]
        if good:
            override[sid] = good
    return override, skipped


def fmt(sections: dict[str, dict[str, str]]) -> str:
    return "\n".join(f"[{n}]\n" + "".join(f"{k}={v}\n" for k, v in sorted(sections[n].items()))
                     for n in sorted(sections))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    modules, schema_dir, out = map(Path, argv)
    read_ini = _defaults_module().read_defaults_ini
    defaults: dict[str, dict[str, str]] = {}
    for ini in own_defaults(modules):
        for path, keys in read_ini(ini.read_text(encoding="utf-8")).items():
            if path in defaults:
                raise SystemExit(f"make-override: {path} is set by two modules")
            defaults[path] = keys
    override, skipped = build(defaults, read_schemas(schema_dir))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("# Elite out-of-box defaults. Made by packaging/make-override.py from "
                   "the own modules' defaults.ini.\n\n" + fmt(override), encoding="utf-8")
    for s in skipped:
        print(f"make-override: not in the installed schema, left out: {s}", file=sys.stderr)
    print(f"make-override: {sum(map(len, override.values()))} defaults in {len(override)} schemas")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
