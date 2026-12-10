# SPDX-License-Identifier: Apache-2.0
"""Build Extension List with upstream's own meson build (target=system).

Upstream ships one release per GNOME major, vendored as vendor/extension-list/<major>/.
Tools: meson (>= 1.10), ninja, sassc, msgfmt, glib-compile-schemas.
"""
import shutil
import tempfile
from pathlib import Path

import elite_build as eb

TOOLS = ['meson', 'ninja', 'sassc', 'msgfmt', 'glib-compile-schemas']

UUID = "extension-list@tu.berry"


def build(src: Path, out: Path, shell: int) -> Path:
    ext = eb.fresh_dir(out / UUID)
    with tempfile.TemporaryDirectory(prefix="elite-extension-list-") as tmp:
        tmp = Path(tmp)
        eb.run(["meson", "setup", str(tmp / "build"), str(src), "-Dtarget=system", "--prefix=/usr"])
        eb.run(["meson", "install", "-C", str(tmp / "build"), "--destdir", str(tmp / "root")])
        share = tmp / "root" / "usr" / "share"
        shutil.copytree(share / "gnome-shell" / "extensions" / UUID, ext, dirs_exist_ok=True)
        eb.copy_glob(share / "glib-2.0" / "schemas", "*.gschema.xml", ext / "schemas")
        if (share / "locale").is_dir():
            shutil.copytree(share / "locale", ext / "locale")
    eb.compile_schemas(ext / "schemas")
    eb.copy(src / "LICENSE.md", ext / "LICENSE.md")
    return ext
