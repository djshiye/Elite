"""Everbar: plain GJS, put together by its own build script (which also writes the size classes of its stylesheet).

Tools: bash, tar, glib-compile-schemas.
"""

from pathlib import Path
import json
import subprocess

TOOLS = ["bash", "tar", "glib-compile-schemas"]

UUID = "everbar@djshiye.github.io"


def build(src: Path, out: Path, shell: int) -> Path:
    dest = out / UUID
    subprocess.run(["bash", str(src / "tools/build.sh"), str(dest.resolve())], check=True, stdout=subprocess.DEVNULL)
    (dest / "schemas/gschemas.compiled").unlink()
    return dest


def version(src: Path) -> str:
    """The version people know it by (version-name in its metadata.json), for module.json."""
    return str(json.loads((src / "metadata.json").read_text())["version-name"])
