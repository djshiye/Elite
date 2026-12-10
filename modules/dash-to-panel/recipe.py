# SPDX-License-Identifier: Apache-2.0
"""Build Dash to Panel the way its upstream Makefile's _build target does.

Tools: glib-compile-schemas, msgfmt.
"""
import json
from pathlib import Path

import elite_build as eb

TOOLS = ['glib-compile-schemas', 'msgfmt']

UUID = "dash-to-panel@jderose9.github.com"
MANIFEST = json.loads((Path(__file__).parent / "module.json").read_text())


def build(src: Path, out: Path, shell: int) -> Path:
    ext = eb.fresh_dir(out / UUID)
    eb.copy_glob(src / "src", "*.js", ext)
    eb.copy(src / "src" / "stylesheet.css", ext / "stylesheet.css")
    for name in ("metadata.json", "COPYING", "README.md"):
        eb.copy(src / name, ext / name)
    eb.copy_glob(src / "ui", "*.ui", ext / "ui")
    eb.copy_glob(src / "img", "*", ext / "img")
    eb.copy(src / "media/design/svg/dash-to-panel-logo-light.svg", ext / "img" / "dash-to-panel-logo-light.svg")
    eb.copy_glob(src / "schemas", "*.gschema.xml", ext / "schemas")
    eb.compile_schemas(ext / "schemas")
    eb.compile_translations(src / "po", ext / "locale", "dash-to-panel")
    tag = MANIFEST["upstream"]["tag"]  # "v74" -> 74, as upstream's release build does
    eb.set_metadata(ext, version=int(tag.lstrip("v")), commit=MANIFEST["upstream"]["ref"])
    return ext
