# SPDX-License-Identifier: Apache-2.0
"""Small, dependency-free helpers shared by modules/<id>/recipe.py files."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    """Run a build tool, never through a shell, and fail loudly."""
    exe = shutil.which(cmd[0])
    if exe is None:
        raise SystemExit(f"missing build tool: {cmd[0]}")
    subprocess.run([exe, *cmd[1:]], cwd=cwd, check=True)


def detect_shell_major() -> int | None:
    exe = shutil.which("gnome-shell")
    if not exe:
        return None
    out = subprocess.run([exe, "--version"], capture_output=True, text=True, check=False).stdout
    m = re.search(r"(\d+)\.", out)
    return int(m.group(1)) if m else None


def fresh_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


def copy_glob(src_dir: Path, pattern: str, dst_dir: Path) -> None:
    matches = sorted(src_dir.glob(pattern))
    if not matches:
        raise SystemExit(f"nothing matched {src_dir}/{pattern}")
    for p in matches:
        copy(p, dst_dir / p.name)


def compile_schemas(schema_dir: Path) -> None:
    run(["glib-compile-schemas", "--strict", str(schema_dir)])


def compile_translations(po_dir: Path, locale_dir: Path, domain: str) -> int:
    """po/<lang>.po -> locale/<lang>/LC_MESSAGES/<domain>.mo"""
    count = 0
    for po in sorted(po_dir.glob("*.po")):
        target = locale_dir / po.stem / "LC_MESSAGES" / f"{domain}.mo"
        target.parent.mkdir(parents=True, exist_ok=True)
        run(["msgfmt", "--check-format", "-o", str(target), str(po)])
        count += 1
    return count


def set_metadata(ext_dir: Path, **fields) -> None:
    path = ext_dir / "metadata.json"
    data = json.loads(path.read_text())
    data.update({k.replace("_", "-"): v for k, v in fields.items() if v is not None})
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def install_extension_tree(tree: Path, destdir: Path, prefix: str = "/usr") -> Path:
    """Install a built <uuid>/ tree system-wide inside a staging root.

    Schemas go to share/glib-2.0/schemas (compiled by the distro trigger) and
    translations to share/locale, the layout distro packages use.
    """
    share = destdir / prefix.lstrip("/") / "share"
    target = share / "gnome-shell" / "extensions" / tree.name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(tree, target)
    schemas = target / "schemas"
    if schemas.is_dir():
        for xml in schemas.glob("*.gschema.xml"):
            copy(xml, share / "glib-2.0" / "schemas" / xml.name)
        shutil.rmtree(schemas)
    locale = target / "locale"
    if locale.is_dir():
        shutil.copytree(locale, share / "locale", dirs_exist_ok=True)
        shutil.rmtree(locale)
    for root, dirs, files in os.walk(target):
        for d in dirs:
            os.chmod(Path(root) / d, 0o755)
        for f in files:
            os.chmod(Path(root) / f, 0o644)
    return target


def apply_patch(patch: Path, root: Path, strip: str = "") -> None:
    """Apply a unified diff to the copied files under root, with no fuzz.

    Every hunk's old lines must appear exactly once in the target file, so a patch that no longer
    fits the vendored upstream fails the build instead of landing in the wrong place. Text before
    the first `--- ` line is the patch's description. Only edits to existing files are supported.
    `strip` drops a leading folder from the patch's paths (upstream's src/ when root is the built
    extension).
    """
    lines = patch.read_text(encoding="utf-8").splitlines(keepends=True)
    i = 0
    while i < len(lines):
        if not lines[i].startswith("--- "):
            i += 1
            continue
        if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
            raise SystemExit(f"{patch.name}: malformed file header")
        rel = lines[i + 1][4:].strip().split("\t")[0]
        rel = rel[2:] if rel.startswith("b/") else rel
        if strip:
            if not rel.startswith(strip):
                raise SystemExit(f"{patch.name}: {rel} is not under {strip}")
            rel = rel[len(strip):]
        target = (root / rel).resolve()
        if root.resolve() not in target.parents:
            raise SystemExit(f"{patch.name}: refuses a path outside the tree: {rel}")
        text = target.read_text(encoding="utf-8")
        i += 2
        while i < len(lines) and lines[i].startswith("@@"):
            i += 1
            old, new = [], []
            while i < len(lines) and lines[i][:1] in (" ", "-", "+", "\\", "\n"):
                tag, body = lines[i][:1], lines[i][1:]
                if tag == "\n":                       # an empty context line whose space was trimmed
                    tag, body = " ", "\n"
                if tag in (" ", "-"):
                    old.append(body)
                if tag in (" ", "+"):
                    new.append(body)
                i += 1
            before, after = "".join(old), "".join(new)
            if text.count(before) != 1:
                raise SystemExit(f"{patch.name}: a hunk does not fit {rel} "
                                 "(upstream changed; update the patch)")
            text = text.replace(before, after)
        target.write_text(text, encoding="utf-8")


def apply_patches(module_dir: Path, root: Path, strip: str = "") -> list[str]:
    """Apply modules/<id>/patches/*.patch in name order; returns the names applied."""
    applied = []
    for p in sorted((module_dir / "patches").glob("*.patch")):
        apply_patch(p, root, strip)
        applied.append(p.name)
    return applied
