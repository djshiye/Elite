#!/usr/bin/env python3
"""Keep Dino's own extensions in step with their own repositories.

Each extension still lives in its own GitHub repository (its "upstream"). Elite copies in
only the files it needs, under vendor/<id>/, and pins the exact upstream commit in
vendor/upstreams.lock.json. Nobody edits vendor/ by hand: fix things upstream, then sync.

    tools/upstream.py check [--json] [ID ...]   is a newer upstream commit out? (no changes)
    tools/upstream.py sync [ID ...]             copy in the newest upstream commit
    tools/upstream.py sync ID --commit SHA      copy in one exact commit (to pin or roll back)
    tools/upstream.py verify [ID ...]           vendor/ still matches the lock, byte for byte

No ID means every module in vendor/upstreams.json. Only the Python standard library and git
are used. Upstream URLs must be https://github.com/ addresses; nothing is ever run from the
copied files, and links that point outside a module are refused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"
CONFIG = VENDOR / "upstreams.json"
LOCK = VENDOR / "upstreams.lock.json"

# Repositories may use SHA-1 (40 hex) or SHA-256 (64 hex) object ids.
SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
REPO_RE = re.compile(r"^https://(?:github\.com|gitlab\.com|gitlab\.gnome\.org)/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+$")
# Never copied: VCS and CI files (a vendored .gitignore could silently untrack files),
# caches, and compiled schemas (recipes compile them for the target GNOME).
SKIP_NAMES = {".git", ".github", ".gitlab-ci.yml", ".gitignore", ".gitattributes", "__pycache__",
              "node_modules", ".DS_Store", "gschemas.compiled"}
SKIP_SUFFIXES = (".pyc", ".pyo")


class UpstreamError(Exception):
    pass


# ---------------------------------------------------------------- config and lock

def load_config() -> dict[str, dict]:
    data = json.loads(CONFIG.read_text())
    mods = {k: v for k, v in data.items() if not k.startswith("_")}
    for mid, mod in mods.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", mid):
            raise UpstreamError(f"{mid}: module ids are lowercase letters, digits and dashes")
        if not REPO_RE.fullmatch(mod.get("repo", "")):
            raise UpstreamError(f"{mid}: repo must be an https:// address on github.com, gitlab.com or gitlab.gnome.org")
        track = mod.get("track", "branch")
        if track not in ("branch", "tag"):
            raise UpstreamError(f"{mid}: track is 'branch' or 'tag'")
        if track == "tag":
            try:
                re.compile(mod["tag_pattern"])
            except (KeyError, re.error) as e:
                raise UpstreamError(f"{mid}: track 'tag' needs a valid tag_pattern ({e})")
        for pat in mod.get("exclude", []):
            if not isinstance(pat, str) or not pat:
                raise UpstreamError(f"{mid}: exclude entries are glob strings")
        for inc in mod.get("include", []):
            safe_rel(mid, inc)
    return mods


def load_lock() -> dict[str, dict]:
    return json.loads(LOCK.read_text()) if LOCK.exists() else {}


def save_lock(lock: dict[str, dict]) -> None:
    tmp = LOCK.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(sorted(lock.items())), indent=2) + "\n")
    os.replace(tmp, LOCK)


def pick(mods: dict[str, dict], ids: list[str]) -> list[str]:
    unknown = [i for i in ids if i not in mods]
    if unknown:
        raise UpstreamError(f"unknown module(s): {', '.join(unknown)}; known: {', '.join(mods)}")
    return ids or list(mods)


# ---------------------------------------------------------------- git

def git(*args: str, cwd: Path | None = None) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1")
    res = subprocess.run(["git", *args], cwd=cwd, env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    if res.returncode != 0:
        raise UpstreamError(f"git {' '.join(args[:2])} failed: {res.stderr.strip()[-400:]}")
    return res.stdout


def version_key(tag: str) -> tuple:
    """Natural order: v1.10 after v1.9, numbers compared as numbers."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|[^\d]+", tag))


def latest(mod: dict) -> tuple[str, str]:
    """The upstream commit to follow and its ref name: the branch head, or the newest tag."""
    if mod.get("track", "branch") == "tag":
        out = git("ls-remote", "--tags", "--", mod["repo"])
        pat = re.compile(mod["tag_pattern"])
        tags: dict[str, str] = {}
        for line in out.splitlines():
            sha, _, ref = line.partition("\t")
            name = ref.removeprefix("refs/tags/")
            peeled = name.endswith("^{}")
            name = name.removesuffix("^{}")
            if pat.fullmatch(name) and (peeled or name not in tags):
                tags[name] = sha  # the peeled (commit) id wins over an annotated tag's own id
        if not tags:
            raise UpstreamError(f"{mod['repo']}: no tag matches {mod['tag_pattern']!r}")
        name = max(tags, key=version_key)
        sha, ref = tags[name], name
    else:
        branch = mod.get("branch", "main")
        out = git("ls-remote", "--", mod["repo"], f"refs/heads/{branch}")
        sha, ref = (out.split()[0] if out.strip() else ""), branch
    if not SHA_RE.fullmatch(sha):
        raise UpstreamError(f"{mod['repo']}: {ref} not found")
    return sha, ref


def fetch(mod: dict, sha: str, dest: Path) -> None:
    fmt = "sha256" if len(sha) == 64 else "sha1"
    git("init", "-q", f"--object-format={fmt}", str(dest))
    git("fetch", "-q", "--depth", "1", "--no-tags", "--", mod["repo"], sha, cwd=dest)
    git("-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD", cwd=dest)
    got = git("rev-parse", "HEAD", cwd=dest).strip()
    if got != sha:
        raise UpstreamError(f"{mod['repo']}: asked for {sha}, got {got}")


def prepare(mid: str, mod: dict, checkout: Path) -> None:
    """Build steps for modules that ship compiled output (Spawn is TypeScript).

    They run only when syncing (on a developer machine or in the sync workflow), never when
    packaging, so packages build offline. npm runs with install scripts turned off.
    """
    for step in mod.get("prepare", []):
        if not isinstance(step, list) or not step or not all(isinstance(a, str) for a in step):
            raise UpstreamError(f"{mid}: each prepare step is a list of strings")
        if step[0] == "npm" and "--ignore-scripts" not in step:
            raise UpstreamError(f"{mid}: npm steps must use --ignore-scripts")
        res = subprocess.run(step, cwd=checkout, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=900,
                             env=dict(os.environ, npm_config_ignore_scripts="true"))
        if res.returncode != 0:
            raise UpstreamError(f"{mid}: {' '.join(step)} failed:\n{res.stdout[-1500:]}")


def safe_rel(mid: str, rel: str) -> None:
    p = Path(rel)
    if not rel or p.is_absolute() or ".." in p.parts:
        raise UpstreamError(f"{mid}: path {rel!r} must stay inside the module")


# ---------------------------------------------------------------- files

def skipped(name: str) -> bool:
    return name in SKIP_NAMES or name.endswith(SKIP_SUFFIXES)


def excluded(rel: Path, patterns: list[str]) -> bool:
    """A glob matches the path from the module root, or any single name in it."""
    posix = rel.as_posix()
    return any(fnmatch.fnmatchcase(posix, p) or fnmatch.fnmatchcase(posix, p.rstrip("/") + "/*")
               or any(fnmatch.fnmatchcase(part, p) for part in rel.parts) for p in patterns)


def copy_includes(src: Path, dest: Path, includes: list[str], exclude: list[str] = ()) -> None:
    root = src.resolve()
    for inc in includes:
        s = src / inc
        if not s.exists() and not s.is_symlink():
            raise UpstreamError(f"{inc}: not in the upstream repository (update upstreams.json)")
        items = [s] if not s.is_dir() or s.is_symlink() else [s, *sorted(s.rglob("*"))]
        for item in items:
            rel = item.relative_to(src)
            if any(skipped(part) for part in rel.parts) or excluded(rel, list(exclude)):
                continue
            out = dest / rel
            if item.is_symlink():
                target = (item.parent / os.readlink(item)).resolve()
                if root not in target.parents:
                    raise UpstreamError(f"{rel}: link points outside the repository, refused")
                out.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(os.readlink(item), out)
            elif item.is_dir():
                out.mkdir(parents=True, exist_ok=True)
            elif item.is_file():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, out)


def tree_hash(path: Path) -> str:
    """One hash over every file name, mode bit that matters, and content."""
    h = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if not p.is_dir() or p.is_symlink()):
        rel = item.relative_to(path).as_posix()
        if item.is_symlink():
            h.update(f"L {rel} {os.readlink(item)}\n".encode())
        else:
            exe = "x" if os.access(item, os.X_OK) else "-"
            h.update(f"F {rel} {exe} {hashlib.sha256(item.read_bytes()).hexdigest()}\n".encode())
    return h.hexdigest()


def read_version(path: Path, mod: dict) -> str:
    vf = mod.get("version_file")
    if not vf or not (path / vf).is_file():
        return ""
    try:
        meta = json.loads((path / vf).read_text())
    except ValueError:
        return ""
    return str(meta.get("version-name") or meta.get("version") or "")


# ---------------------------------------------------------------- commands

def cmd_check(mods: dict, ids: list[str], as_json: bool) -> int:
    lock = load_lock()
    rows = []
    for mid in ids:
        cur = lock.get(mid, {})
        try:
            head, ref = latest(mods[mid])
            err = ""
        except UpstreamError as e:
            head, ref, err = "", "", str(e)
        rows.append({
            "id": mid,
            "repo": mods[mid]["repo"],
            "current_commit": cur.get("commit", ""),
            "current_version": cur.get("version", ""),
            "latest_commit": head,
            "latest_ref": ref,
            "update_available": bool(head) and head != cur.get("commit"),
            "error": err,
        })
    if as_json:
        print(json.dumps(rows, indent=2))
    else:
        for r in rows:
            if r["error"]:
                state = f"could not check: {r['error']}"
            elif r["update_available"]:
                state = f"update available ({r['current_commit'][:7] or 'not synced'} -> {r['latest_commit'][:7]})"
            else:
                state = f"up to date ({r['current_version'] or r['current_commit'][:7]})"
            print(f"{r['id']:<14} {state}")
    return 1 if any(r["error"] for r in rows) else 0


def license_hash(path: Path, mod: dict) -> str:
    lf = mod.get("license_file", "LICENSE")
    f = path / lf
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else ""


def cmd_sync(mods: dict, ids: list[str], commit: str | None, accept_license: bool) -> int:
    if commit and (len(ids) != 1 or not SHA_RE.fullmatch(commit)):
        raise UpstreamError("--commit needs exactly one module and a full commit id (40 or 64 characters)")
    lock = load_lock()
    changed = []
    for mid in ids:
        mod = mods[mid]
        if commit:
            sha, ref = commit, commit
        else:
            sha, ref = latest(mod)
        cur = lock.get(mid, {})
        if (sha == cur.get("commit") and (VENDOR / mid).is_dir()
                and tree_hash(VENDOR / mid) == cur.get("tree_sha256")):
            print(f"{mid:<14} already at {sha[:7]}")
            continue
        with tempfile.TemporaryDirectory(prefix=f"elite-{mid}-") as tmp:
            checkout, stage = Path(tmp) / "src", Path(tmp) / "out"
            fetch(mod, sha, checkout)
            stage.mkdir()
            prepare(mid, mod, checkout)
            copy_includes(checkout, stage, mod["include"], mod.get("exclude", []))
            for src_rel, dest_rel in mod.get("prepared", {}).items():
                safe_rel(mid, src_rel), safe_rel(mid, dest_rel)
                built = checkout / src_rel
                if not built.is_dir():
                    raise UpstreamError(f"{mid}: the build did not make {src_rel}")
                tmp_out = Path(tmp) / "prepared"
                copy_includes(built.parent, tmp_out, [built.name])
                shutil.copytree(tmp_out / built.name, stage / dest_rel, symlinks=True)
                shutil.rmtree(tmp_out)
            version = read_version(stage, mod)
            lic = license_hash(stage, mod)
            if not lic:
                raise UpstreamError(f"{mid}: no license file ({mod.get('license_file', 'LICENSE')}) "
                                    "in the copied files; add it to include or set license_file")
            if cur.get("license_sha256") and lic != cur["license_sha256"] and not accept_license:
                raise UpstreamError(f"{mid}: the upstream license file changed. Read it, then run "
                                    f"tools/upstream.py sync {mid} --accept-license-change")
            digest = tree_hash(stage)
            final = VENDOR / mid
            old = VENDOR / f".{mid}.old"
            shutil.rmtree(old, ignore_errors=True)
            if final.exists():
                final.rename(old)
            shutil.copytree(stage, final, symlinks=True)
            shutil.rmtree(old, ignore_errors=True)
        lock[mid] = {
            "repo": mod["repo"],
            "ref": ref,
            "commit": sha,
            "version": version,
            "license": mod.get("license", ""),
            "license_sha256": lic,
            "tree_sha256": digest,
            "synced": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        save_lock(lock)
        changed.append(f"{mid} {version or sha[:7]}")
        print(f"{mid:<14} synced {sha[:7]} ({version or 'no version'})")
    if changed and os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"changed={', '.join(changed)}\n")
    return 0


def cmd_verify(mods: dict, ids: list[str]) -> int:
    lock = load_lock()
    bad = 0
    for mid in ids:
        want = lock.get(mid, {}).get("tree_sha256")
        path = VENDOR / mid
        if not want or not path.is_dir():
            print(f"{mid:<14} NOT SYNCED: run tools/upstream.py sync {mid}")
            bad += 1
        elif tree_hash(path) != want:
            print(f"{mid:<14} CHANGED BY HAND: fix it upstream, then run tools/upstream.py sync {mid}")
            bad += 1
        else:
            print(f"{mid:<14} ok ({lock[mid].get('version') or lock[mid]['commit'][:7]})")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="is a newer upstream commit out?")
    c.add_argument("--json", action="store_true")
    c.add_argument("ids", nargs="*")
    s = sub.add_parser("sync", help="copy in the newest (or a given) upstream commit")
    s.add_argument("--commit")
    s.add_argument("--accept-license-change", action="store_true",
                   help="after reading it, accept a changed upstream license file")
    s.add_argument("ids", nargs="*")
    v = sub.add_parser("verify", help="vendor/ matches the lock")
    v.add_argument("ids", nargs="*")
    args = ap.parse_args(argv)
    try:
        mods = load_config()
        ids = pick(mods, args.ids)
        if args.cmd == "check":
            return cmd_check(mods, ids, args.json)
        if args.cmd == "sync":
            return cmd_sync(mods, ids, args.commit, args.accept_license_change)
        return cmd_verify(mods, ids)
    except UpstreamError as e:
        print(f"upstream: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
