"""Tray Icons: plain GJS, copied as is. Its schema stays in <uuid>/schemas/; packaging moves it to the system schemas folder."""

from pathlib import Path
import shutil

UUID = "trayicons@djshiye.github.io"


def build(src: Path, out: Path, shell: int) -> Path:
    dest = out / UUID
    shutil.copytree(src / UUID, dest, symlinks=False, ignore=shutil.ignore_patterns("gschemas.compiled"))
    return dest


def version(src: Path) -> str:
    """The version people know it by (version-name in its metadata.json), for module.json."""
    import json
    return str(json.loads((src / "trayicons@djshiye.github.io/metadata.json").read_text())["version-name"])
