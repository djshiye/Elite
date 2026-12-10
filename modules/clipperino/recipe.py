"""Clipperino: plain GJS in extension/. Its schema goes to the system schemas folder."""

from pathlib import Path
import shutil

UUID = "clipperino@djshiye.github.io"


# GSettings schema files, relative to vendor/<id>/, installed to the system schemas folder.
SCHEMA_FILES = ["extension/schemas/org.gnome.shell.extensions.clipperino.gschema.xml"]


def build(src: Path, out: Path, shell: int) -> None:
    shutil.copytree(src / "extension", out / UUID, symlinks=False, ignore=shutil.ignore_patterns("schemas"))


def install(src: Path, destdir: Path, shell: int, prefix: str = "/usr") -> None:
    """The app icon the extension's About page and software centres use."""
    icon = "data/icons/hicolor/scalable/apps/io.github.djshiye.Clipperino.svg"
    target = destdir / prefix.lstrip("/") / "share" / icon.removeprefix("data/")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src / icon, target)
    target.chmod(0o644)
