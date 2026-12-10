"""Tray Icons: plain GJS, copied as is. Its schema goes to the system schemas folder."""

from pathlib import Path
import shutil

UUID = "trayicons@djshiye.github.io"


# GSettings schema files, relative to vendor/<id>/, installed to the system schemas folder.
SCHEMA_FILES = ["trayicons@djshiye.github.io/schemas/org.gnome.shell.extensions.trayicons.gschema.xml"]


def build(src: Path, out: Path, shell: int) -> None:
    dest = out / UUID
    shutil.copytree(src / UUID, dest, symlinks=False, ignore=shutil.ignore_patterns("schemas"))
