"""Spawn: TypeScript. At sync time prepare() runs Spawn's own release build in the
checkout (npm with install scripts off), and only that compiled build is vendored, so
packaging needs no network and no Node.js."""

import os
from pathlib import Path
import shutil
import subprocess

UUID = "spawn@djshiye.github.io"


def prepare(checkout: Path, shell: int | None) -> Path:
    env = dict(os.environ, npm_config_ignore_scripts="true")
    subprocess.run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                   cwd=checkout, env=env, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["tools/build.sh", "--release", "--out", ".elite-build"],
                   cwd=checkout, env=env, check=True, stdout=subprocess.DEVNULL)
    built = checkout / ".elite-build" / "build"
    (built / ".built").unlink(missing_ok=True)
    return built


def build(src: Path, out: Path, shell: int) -> Path:
    if not (src / "extension.js").is_file():
        raise RuntimeError("vendor/spawn is not Spawn's compiled build: sync Spawn again")
    dest = out / UUID
    shutil.copytree(src, dest, symlinks=False,
                    ignore=shutil.ignore_patterns("gschemas.compiled", ".built", "*.d.ts", "LICENSE"))
    return dest


def version(src: Path) -> str:
    """The version people know it by (version-name in its metadata.json), for module.json."""
    import json
    return str(json.loads((src / "metadata.json").read_text())["version-name"])
