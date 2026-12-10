"""Spawn: TypeScript. The vendored tree already holds Spawn's own release build (build/),
made when it was synced, so packaging needs no network and no Node.js."""

from pathlib import Path
import shutil

UUID = "spawn@djshiye.github.io"


# GSettings schema files, relative to vendor/<id>/, installed to the system schemas folder.
SCHEMA_FILES = ["build/schemas/org.gnome.shell.extensions.spawn.gschema.xml"]


def build(src: Path, out: Path, shell: int) -> None:
    built = src / "build"
    if not (built / "extension.js").is_file():
        raise RuntimeError("vendor/spawn/build is missing: sync Spawn again (it runs Spawn's release build)")
    shutil.copytree(built, out / UUID, symlinks=False,
                    ignore=shutil.ignore_patterns("schemas", ".built", "*.d.ts"))
