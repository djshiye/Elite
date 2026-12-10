#!/usr/bin/env python3
"""Validate the module manifests and write registry.json.

  python3 -I tools/registry.py --check
      validate every modules/<id>/module.json for every GNOME major Elite supports
  python3 -I tools/registry.py --shell 51 --out registry.json [--module-dir-prefix /usr/share/elite/modules]
      write the registry for one GNOME major

Needs only the Python standard library (no PyGObject), so it runs on any build machine.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from elite import SUPPORTED_SHELLS, __version__  # noqa: E402
from elite.registry import RegistryError, build_registry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modules", type=Path, default=ROOT / "modules", help="modules folder (default: the repo's)")
    ap.add_argument("--check", action="store_true", help="validate for every supported GNOME major")
    ap.add_argument("--shell", help="GNOME major to build the registry for, e.g. 51")
    ap.add_argument("--out", type=Path, help="write registry.json here (default: standard output)")
    ap.add_argument("--module-dir-prefix", type=Path, default=Path("/usr/share/elite/modules"),
                    help="where module folders are installed")
    args = ap.parse_args(argv)

    if args.check:
        failed = False
        for major in SUPPORTED_SHELLS:
            try:
                reg = build_registry(args.modules, major, module_dir_prefix=args.module_dir_prefix)
                print(f"GNOME {major}: {len(reg['modules'])} modules OK ({', '.join(m['id'] for m in reg['modules'])})")
            except RegistryError as e:
                failed = True
                print(f"GNOME {major}: {e}", file=sys.stderr)
        return 1 if failed else 0

    if not args.shell:
        ap.error("--shell is required unless --check is given")
    try:
        reg = build_registry(args.modules, args.shell, module_dir_prefix=args.module_dir_prefix,
                             elite_version=__version__)
    except RegistryError as e:
        print(e, file=sys.stderr)
        return 1
    text = json.dumps(reg, indent=2, ensure_ascii=False, sort_keys=False) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
