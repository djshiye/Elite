# SPDX-License-Identifier: Apache-2.0
"""Build Deja Window with the file list of upstream's scripts/pack.sh.

Elite's patches in patches/ are applied to the copy, never to vendor/ (which stays byte for byte
upstream, so `vendor.py verify` and `audit` keep working). A patch that stops fitting a newer
upstream fails the build.

Tools: glib-compile-schemas.
"""
from pathlib import Path

import elite_build as eb

TOOLS = ['glib-compile-schemas']

UUID = "deja-window@mcast.gnomext.com"
HERE = Path(__file__).resolve().parent


def build(src: Path, out: Path, shell: int) -> Path:
    s = src / "src"
    ext = eb.fresh_dir(out / UUID)
    for name in ("extension.js", "metadata.json", "prefs.js", "windowMenu.js",
                 "icons/deja-window-symbolic.png", "icons/globe-symbolic.svg"):
        eb.copy(s / name, ext / name)
    # The patches name upstream paths (src/extension.js); the extension's root is upstream's src/.
    eb.apply_patches(HERE, ext, strip="src/")
    eb.copy_glob(s / "schemas", "*.gschema.xml", ext / "schemas")
    eb.compile_schemas(ext / "schemas")
    for name in ("README.md", "LICENSE"):
        eb.copy(src / name, ext / name)
    return ext
