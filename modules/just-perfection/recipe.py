# SPDX-License-Identifier: Apache-2.0
"""Build Just Perfection like upstream's scripts/build.sh (gnome-extensions pack).

Tools: glib-compile-resources, glib-compile-schemas, msgfmt.
"""
from pathlib import Path

import elite_build as eb

TOOLS = ['glib-compile-resources', 'glib-compile-schemas', 'msgfmt']

UUID = "just-perfection-desktop@just-perfection"


def build(src: Path, out: Path, shell: int) -> Path:
    s = src / "src"
    ext = eb.fresh_dir(out / UUID)
    for name in ("extension.js", "prefs.js", "metadata.json", "stylesheet.css"):
        eb.copy(s / name, ext / name)
    eb.copy(s / "lib", ext / "lib")
    eb.run(["glib-compile-resources", "--sourcedir", str(s / "data"),
            "--target", str(ext / "resources.gresource"), str(s / "data" / "resources.gresource.xml")])
    eb.copy_glob(s / "schemas", "*.gschema.xml", ext / "schemas")
    eb.compile_schemas(ext / "schemas")
    eb.compile_translations(src / "po", ext / "locale", "just-perfection")
    for name in ("LICENSE", "CHANGELOG.md"):
        eb.copy(src / name, ext / name)
    return ext
