"""Clipperino: plain GJS in extension/. Its schema stays in <uuid>/schemas/; packaging moves it to the system schemas folder."""

from pathlib import Path
import shutil

UUID = "clipperino@djshiye.github.io"


def build(src: Path, out: Path, shell: int) -> Path:
    dest = out / UUID
    shutil.copytree(src / "extension", dest, symlinks=False, ignore=shutil.ignore_patterns("gschemas.compiled"))
    return dest


def install(src: Path, destdir: Path, shell: int, prefix: str = "/usr") -> None:
    """The app icon the extension's About page and software centres use."""
    icon = "data/icons/hicolor/scalable/apps/io.github.djshiye.Clipperino.svg"
    target = destdir / prefix.lstrip("/") / "share" / icon.removeprefix("data/")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src / icon, target)
    target.chmod(0o644)


def version(src: Path) -> str:
    """The version people know it by (version-name in its metadata.json), for module.json."""
    import json
    return str(json.loads((src / "extension/metadata.json").read_text())["version-name"])
