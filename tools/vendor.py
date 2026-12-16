#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Elite's one tool for vendored modules: pin, update, verify, build, install.

Each module keeps its upstream pin in modules/<id>/module.json:

    "upstream": {
      "repo": "https://github.com/owner/name",
      "tag_pattern": "^v(\\d+)$",             # or "branch": "main" for untagged repos
      "tag": "v74", "ref": "<full commit id>",
      "tree_sha256": "<hash of vendor/<id>/>",
      "license_file": "COPYING", "license_sha256": "<hash>",
      "exclude": ["media/**"]                   # optional, on top of the defaults
    }

A module that ships one release per GNOME version uses "variants" instead,
keyed by shell major, with its tag pattern containing {major}:

    "upstream": {"repo": ..., "tag_pattern": "^{major}\\.(\\d+)$",
                 "license_file": ..., "variants": {"51": {"tag", "ref", "version", "tree_sha256", "license_sha256"}}}

and its source lives in vendor/<id>/<major>/.

Commands
    list                         modules and their pins
    check-updates [--json]       newer upstream releases than the pins (network)
    sync <id> [--to TAG|REF] [--shell N] [--accept-license-change]
                                 replace vendor/<id> with upstream at TAG/REF
                                 (default: newest) and rewrite the pin
    sync all-updates             sync every pin that has a newer upstream (writes
                                 changed=<ids> to $GITHUB_OUTPUT in CI)
    verify [id...]               re-hash vendored trees against the pins (offline)
    audit  [id...]               re-download each pinned commit and prove the
                                 vendored tree is byte-identical (network)
    build   <id>|all --out DIR [--shell N]
    install <id>|all --destdir ROOT [--shell N] [--prefix /usr]

Build and install dispatch to modules/<id>/recipe.py:
    prepare(checkout: Path, shell: int | None) -> Path (optional, at sync time:
                                 the tree to vendor, inside the checkout)
    build(src: Path, out: Path, shell: int) -> Path | None   (required; None = no tree)
    install(src: Path, destdir: Path, shell: int, prefix: str)   (optional: system
                                 files such as udev, polkit or systemd units)
    source(root: Path, shell: int) -> Path             (optional)
    TOOLS = ["msgfmt", ...]                            (optional: checked up front)
    version(src: Path) -> str                          (optional: the version people
                                 see, read from the vendored tree at sync time;
                                 default is the tag, else the short commit id)
`install` runs only the recipe's install(); it is a no-op otherwise, because
packaging places built extension trees itself. `install --with-extension` also
installs the extension: <prefix>/share/gnome-shell/extensions/<uuid>/ with NO
schemas/ dir: schemas go to share/glib-2.0/schemas so Elite's gschema override
applies, translations to share/locale.

Safety: only https remotes on an allowlisted host are fetched, git runs without
hooks or a shell, every fetched commit is checked against the pin, symlinks
and files outside the tree are refused, and a changed license file stops sync
until a person accepts it. Standard library only.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
MODULES = ROOT / "modules"
VENDOR = ROOT / "vendor"

ALLOWED_HOSTS = {"github.com", "gitlab.gnome.org", "gitlab.com"}
# Never vendored: VCS and CI metadata, nested ignore files (they could silently
# untrack vendored files in Elite's own git), and generated binaries we rebuild.
DEFAULT_EXCLUDES = [
    ".git", ".git/**", ".github/**", ".gitlab/**", ".gitlab-ci.yml",
    ".gitignore", "**/.gitignore", ".gitmodules", "**/.gitattributes", ".gitattributes",
    "**/gschemas.compiled", "**/*.gresource", "**/*.mo", "**/*.zip",
    "node_modules/**",
]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elite_build  # noqa: E402  (shared helpers for recipes)

# ----------------------------------------------------------------- utilities

class VendorError(Exception):
    pass


def fail(msg: str) -> None:
    print(f"vendor.py: error: {msg}", file=sys.stderr)
    sys.exit(1)


def git(*args: str, cwd: Path | None = None) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_ASKPASS="/bin/false", LC_ALL="C")
    cmd = ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.allow=never",
           "-c", "protocol.https.allow=always", "-c", "advice.detachedHead=false", *args]
    res = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise VendorError(f"git {' '.join(args[:2])} failed: {res.stderr.strip()}")
    return res.stdout


def check_repo_url(url: str) -> str:
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS or u.username or u.port:
        raise VendorError(f"refusing remote {url!r}: only https on {sorted(ALLOWED_HOSTS)}")
    return url


def is_commit_id(s: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", s or ""))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def excluded(rel: str, patterns: list[str]) -> bool:
    for p in patterns:
        if fnmatch.fnmatchcase(rel, p):
            return True
        if p.startswith("**/") and fnmatch.fnmatchcase(rel, p[3:]):  # also at the top level
            return True
        if p.endswith("/**") and (rel == p[:-3] or rel.startswith(p[:-2])):  # the dir itself
            return True
    return False


def list_tree(root: Path, patterns: list[str]) -> list[str]:
    """Relative POSIX paths of regular files to vendor, sorted. Refuses symlinks."""
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = sorted(d for d in dirnames if not excluded(rel_dir + d, patterns))
        for name in filenames:
            rel = rel_dir + name
            if excluded(rel, patterns):
                continue
            p = Path(dirpath) / name
            if p.is_symlink():
                raise VendorError(f"symlink in upstream tree, refusing: {rel}")
            if not p.is_file():
                raise VendorError(f"not a regular file: {rel}")
            files.append(rel)
    for d in list(dirnames):
        if (Path(root) / d).is_symlink():
            raise VendorError(f"symlinked directory in upstream tree, refusing: {d}")
    return sorted(files)


def tree_sha256(root: Path, patterns: list[str] | None = None) -> str:
    """Hash of every vendored file's path, exec bit and content."""
    h = hashlib.sha256()
    for rel in list_tree(root, patterns or []):
        p = root / rel
        mode = "x" if os.access(p, os.X_OK) else "-"
        h.update(f"{rel}\0{mode}\0{sha256_file(p)}\n".encode())
    return h.hexdigest()


def version_key(tag: str, pattern: str) -> tuple | None:
    m = re.fullmatch(pattern, tag)
    if not m:
        return None
    return tuple(int(g) for g in m.groups() if g is not None and g.isdigit())


# ----------------------------------------------------------------- manifests

def module_ids(with_upstream: bool = False) -> list[str]:
    ids = []
    for p in sorted(MODULES.glob("*/module.json")):
        if with_upstream and "upstream" not in load_manifest(p.parent.name):
            continue
        ids.append(p.parent.name)
    return ids


def manifest_path(mid: str) -> Path:
    return MODULES / mid / "module.json"


def load_manifest(mid: str) -> dict:
    path = manifest_path(mid)
    if not path.exists():
        raise VendorError(f"unknown module '{mid}' (no {path.relative_to(ROOT)})")
    return json.loads(path.read_text())


def save_manifest(mid: str, data: dict) -> None:
    manifest_path(mid).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def pins(mid: str, m: dict) -> list[tuple[str | None, dict, Path]]:
    """(variant key or None, pin dict, vendor dir) for each pinned tree."""
    up = m["upstream"]
    if "variants" in up:
        return [(k, v, VENDOR / mid / k) for k, v in sorted(up["variants"].items())]
    return [(None, up, VENDOR / mid)]


def excludes(up: dict) -> list[str]:
    extra = list(up.get("exclude", []))
    for pat in extra:
        if pat.startswith("/") or ".." in Path(pat).parts:
            raise VendorError(f"exclude pattern {pat!r} must be relative and stay inside the tree")
    return DEFAULT_EXCLUDES + extra


# ----------------------------------------------------------------- upstream

def remote_refs(repo: str) -> dict[str, str]:
    """name -> commit id, with annotated tags peeled to their commit."""
    out = git("ls-remote", "--tags", "--heads", check_repo_url(repo))
    refs: dict[str, str] = {}
    for line in out.splitlines():
        oid, name = line.split("\t", 1)
        if name.endswith("^{}"):
            refs[name[:-3]] = oid  # peeled wins
        else:
            refs.setdefault(name, oid)
    return refs


def latest(up: dict, refs: dict[str, str], major: str | None) -> tuple[str | None, str]:
    """Newest (tag, commit) upstream offers for this pin's track."""
    if up.get("branch"):
        name = f"refs/heads/{up['branch']}"
        if name not in refs:
            raise VendorError(f"branch {up['branch']} not found upstream")
        return None, refs[name]
    if not up.get("tag_pattern"):
        raise VendorError("upstream needs either 'branch' or 'tag_pattern' to look for updates")
    pattern = up["tag_pattern"].replace("{major}", major or "")
    best = None
    for name, oid in refs.items():
        if not name.startswith("refs/tags/"):
            continue
        tag = name[len("refs/tags/"):]
        key = version_key(tag, pattern)
        if key is not None and (best is None or key > best[0]):
            best = (key, tag, oid)
    if best is None:
        raise VendorError(f"no upstream tag matches {pattern}")
    return best[1], best[2]


def fetch(repo: str, tag: str | None, ref: str, dest: Path) -> None:
    """Fetch exactly one commit into dest and check it is the pinned one."""
    fmt = "sha256" if len(ref) == 64 else "sha1"
    git("init", "-q", f"--object-format={fmt}", str(dest))
    git("remote", "add", "origin", check_repo_url(repo), cwd=dest)
    want = f"refs/tags/{tag}" if tag else ref
    git("fetch", "-q", "--depth", "1", "--no-tags", "origin", want, cwd=dest)
    got = git("rev-parse", "FETCH_HEAD^{commit}", cwd=dest).strip()
    if got != ref:
        raise VendorError(f"{repo} {tag or ''} resolved to {got}, expected {ref}")
    git("checkout", "-q", "--detach", got, cwd=dest)


def prepare_tree(mid: str, checkout: Path, key: str | None) -> Path:
    """Let a recipe turn a raw checkout into the tree to vendor (e.g. compile
    TypeScript). Most modules vendor the checkout as-is."""
    path = MODULES / mid / "recipe.py"
    if not path.is_file():
        return checkout
    recipe = load_recipe(mid)
    if not hasattr(recipe, "prepare"):
        return checkout
    tree = Path(recipe.prepare(checkout, int(key) if key else None)).resolve()
    if tree != checkout.resolve() and checkout.resolve() not in tree.parents:
        raise VendorError(f"{mid}: prepare() returned a path outside the checkout")
    return tree


def copy_tree(src: Path, dst: Path, patterns: list[str]) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    for rel in list_tree(src, patterns):
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)


# ----------------------------------------------------------------- commands

def cmd_list(_args) -> None:
    for mid in module_ids():
        m = load_manifest(mid)
        line = f"{mid:20} {m.get('name', ''):22}"
        if "upstream" in m:
            for key, pin, _ in pins(mid, m):
                where = pin.get("tag") or pin.get("ref", "")[:12]
                line += f" {('[' + key + '] ') if key else ''}{where}"
            line += f"  ({m.get('license', '?')})"
        print(line)


def cmd_check_updates(args) -> int:
    report = []
    for mid in args.ids or module_ids(with_upstream=True):
        m = load_manifest(mid)
        up = m["upstream"]
        refs = remote_refs(up["repo"])
        for key, pin, _ in pins(mid, m):
            entry = {"id": mid, "variant": key, "current_tag": pin.get("tag"),
                     "current_ref": pin["ref"]}
            try:
                tag, ref = latest(up, refs, key)
                entry.update(latest_tag=tag, latest_ref=ref, update=ref != pin["ref"])
            except VendorError as e:
                entry.update(error=str(e), update=False)
            report.append(entry)
        if "variants" in up and "{major}" in up.get("tag_pattern", ""):
            newest = max(int(k) for k in up["variants"])
            probe = str(newest + 1)
            try:
                tag, ref = latest(up, refs, probe)
                report.append({"id": mid, "variant": probe, "current_tag": None, "current_ref": None,
                               "latest_tag": tag, "latest_ref": ref, "update": True,
                               "note": f"upstream has a release for GNOME {probe}"})
            except VendorError:
                pass
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for r in report:
            name = r["id"] + (f" [{r['variant']}]" if r["variant"] else "")
            if "error" in r:
                print(f"{name:28} ERROR {r['error']}")
            elif r["update"]:
                cur = r["current_tag"] or (r["current_ref"] or "none")[:12]
                new = r["latest_tag"] or r["latest_ref"][:12]
                print(f"{name:28} update available: {cur} -> {new}" + (f"  ({r['note']})" if r.get("note") else ""))
            else:
                print(f"{name:28} up to date ({r['current_tag'] or r['current_ref'][:12]})")
    return 0


def cmd_sync(args) -> int:
    if args.id == "all-updates":
        changed = []
        for mid in module_ids(with_upstream=True):
            m = load_manifest(mid)
            refs = remote_refs(m["upstream"]["repo"])
            for key, pin, path in pins(mid, m):
                _, ref = latest(m["upstream"], refs, key)
                if ref != pin.get("ref") or not path.is_dir() or tree_sha256(path) != pin.get("tree_sha256"):
                    sync_one(mid, None, int(key) if key else None, False)
                    changed.append(mid if key is None else f"{mid}@{key}")
        print("changed: " + (", ".join(changed) or "nothing"))
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"changed={' '.join(changed)}\n")
        return 0
    return sync_one(args.id, args.to, args.shell, args.accept_license_change)


def sync_one(mid: str, to: str | None, shell: int | None, accept_license_change: bool) -> int:
    m = load_manifest(mid)
    up = m["upstream"]
    variants = "variants" in up
    if variants and not shell:
        fail(f"{mid} has one release per GNOME version; pass --shell <major>")
    key = str(shell) if variants else None
    pin = up["variants"].setdefault(key, {}) if variants else up
    dest = VENDOR / mid / key if variants else VENDOR / mid

    refs = remote_refs(up["repo"])
    if to and is_commit_id(to):
        tag, ref = None, to
        if up.get("tag_pattern"):
            tag = next((n[10:] for n, o in refs.items() if n.startswith("refs/tags/") and o == ref), None)
    elif to:
        tag = to
        ref = refs.get(f"refs/tags/{tag}")
        if not ref:
            fail(f"tag {tag} not found in {up['repo']}")
    else:
        tag, ref = latest(up, refs, key)

    with tempfile.TemporaryDirectory(prefix=f"elite-sync-{mid}-") as tmp:
        work = Path(tmp) / "src"
        fetch(up["repo"], tag, ref, work)
        lic = work / up["license_file"]
        if not lic.is_file():
            fail(f"upstream no longer has {up['license_file']}; review its license before vendoring")
        lic_hash = sha256_file(lic)
        old_lic = pin.get("license_sha256")
        if old_lic and lic_hash != old_lic and not accept_license_change:
            fail(f"{mid}: {up['license_file']} changed upstream. Review the new license, then re-run "
                 f"with --accept-license-change and update 'license' in module.json if needed.")
        tree = prepare_tree(mid, work, key)
        copy_tree(tree, dest, excludes(up))
        if not (dest / up["license_file"]).is_file():
            shutil.copy2(lic, dest / up["license_file"])
        meta_file = tree / "metadata.json"
        meta = json.loads(meta_file.read_text()) if meta_file.is_file() else {}

    new_hash = tree_sha256(dest)
    changed = pin.get("ref") != ref
    pin.update({"tag": tag, "ref": ref, "tree_sha256": new_hash, "license_sha256": lic_hash})
    if not tag:
        pin.pop("tag", None)
    version = tag or ref[:12]
    recipe_path = MODULES / mid / "recipe.py"
    if recipe_path.is_file():
        recipe = load_recipe(mid)
        if hasattr(recipe, "version"):
            version = str(recipe.version(dest) or version)
    if variants:
        pin["version"] = version
    else:
        m["version"] = version
    save_manifest(mid, m)
    print(f"{mid}{' [' + key + ']' if key else ''}: {'updated to' if changed else 'refreshed at'} "
          f"{tag or ref[:12]} ({ref})")
    print(f"  tree_sha256 {new_hash}")
    if meta.get("shell-version"):
        print(f"  upstream metadata supports GNOME {', '.join(meta['shell-version'])}")
    print("  Review `git diff --stat vendor/` before committing.")
    return 0


def cmd_verify(args) -> int:
    bad = 0
    for mid in args.ids or module_ids(with_upstream=True):
        m = load_manifest(mid)
        up = m["upstream"]
        for key, pin, path in pins(mid, m):
            name = mid + (f" [{key}]" if key else "")
            problems = []
            if not path.is_dir():
                problems.append(f"{path.relative_to(ROOT)} is missing")
            else:
                if tree_sha256(path) != pin.get("tree_sha256"):
                    problems.append("vendored files differ from the pinned tree_sha256")
                if any(excluded(r, DEFAULT_EXCLUDES) for r in list_tree(path, [])):
                    problems.append("contains files that must not be vendored")
                lic = path / up["license_file"]
                if not lic.is_file():
                    problems.append(f"license file {up['license_file']} is missing")
                elif sha256_file(lic) != pin.get("license_sha256"):
                    problems.append("license file differs from the pin")
            if not is_commit_id(pin.get("ref", "")):
                problems.append("ref is not a full commit id")
            if problems:
                bad += 1
                print(f"FAIL {name}: " + "; ".join(problems))
            else:
                print(f"ok   {name} {pin.get('tag') or pin['ref'][:12]}")
    return 1 if bad else 0


def cmd_audit(args) -> int:
    bad = 0
    for mid in args.ids or module_ids(with_upstream=True):
        m = load_manifest(mid)
        up = m["upstream"]
        for key, pin, path in pins(mid, m):
            name = mid + (f" [{key}]" if key else "")
            with tempfile.TemporaryDirectory(prefix=f"elite-audit-{mid}-") as tmp:
                work = Path(tmp) / "src"
                try:
                    fetch(up["repo"], pin.get("tag"), pin["ref"], work)
                    clean = Path(tmp) / "clean"
                    tree = prepare_tree(mid, work, key)
                    copy_tree(tree, clean, excludes(up))
                    if not (clean / up["license_file"]).is_file():
                        shutil.copy2(work / up["license_file"], clean / up["license_file"])
                    upstream_hash = tree_sha256(clean)
                except VendorError as e:
                    bad += 1
                    print(f"FAIL {name}: {e}")
                    continue
            local = tree_sha256(path) if path.is_dir() else None
            if upstream_hash == pin.get("tree_sha256") == local:
                print(f"ok   {name}: vendored tree matches upstream {pin.get('tag') or ''} {pin['ref']}")
            else:
                bad += 1
                print(f"FAIL {name}: upstream {upstream_hash}, pin {pin.get('tree_sha256')}, vendored {local}")
    return 1 if bad else 0


# ----------------------------------------------------------------- build / install

def load_recipe(mid: str):
    path = MODULES / mid / "recipe.py"
    if not path.is_file():
        fail(f"module '{mid}' has no recipe ({path.relative_to(ROOT)})")
    spec = importlib.util.spec_from_file_location(f"elite_recipe_{mid.replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "build"):
        fail(f"{path.relative_to(ROOT)} has no build()")
    return mod


def resolve_source(mid: str, m: dict, recipe, shell: int) -> Path:
    if hasattr(recipe, "source"):
        src = recipe.source(ROOT, shell)
    elif "variants" in m.get("upstream", {}):
        src = VENDOR / mid / str(shell)
    else:
        src = VENDOR / mid
    if not src.is_dir():
        fail(f"{mid}: no vendored source for GNOME {shell} at {src.relative_to(ROOT)}")
    return src


def check_shell(mid: str, m: dict, shell: int) -> None:
    supported = [str(s) for s in m.get("shell_versions", [])]
    if supported and str(shell) not in supported:
        fail(f"{mid} does not support GNOME Shell {shell} (supports {', '.join(supported)})")


def cmd_build_install(args) -> int:
    shell = args.shell or elite_build.detect_shell_major()
    if shell is None:
        fail("could not detect the GNOME Shell version; pass --shell <major>")
    ids = [i for i in module_ids() if (MODULES / i / "recipe.py").is_file()] if args.id == "all" else [args.id]
    if args.id == "all":
        # A module made for other GNOME majors only (SoundMix: 51) is left out, as the packages do.
        ids = [i for i in ids if str(shell) in [str(s) for s in load_manifest(i).get("shell_versions", [str(shell)])]]
    # Preflight: name every missing build tool at once, before building anything.
    missing = {}
    for mid in ids:
        for tool in getattr(load_recipe(mid), "TOOLS", []):
            if shutil.which(tool) is None:
                missing.setdefault(tool, []).append(mid)
    if missing:
        needs = (f"{t} (needed by {', '.join(ms)})" for t, ms in sorted(missing.items()))
        fail("missing build tools: " + "; ".join(needs))
    failed = []
    for mid in ids:
        try:
            build_install_one(args, mid, shell)
        except (VendorError, subprocess.CalledProcessError, SystemExit, OSError) as e:
            if len(ids) == 1:
                raise
            failed.append(mid)
            print(f"vendor.py: {mid} failed: {e}", file=sys.stderr)
    if failed:
        fail(f"{len(failed)} of {len(ids)} modules failed: {', '.join(failed)}")
    return 0


def build_install_one(args, mid: str, shell: int) -> None:
    if True:
        m = load_manifest(mid)
        check_shell(mid, m, shell)
        recipe = load_recipe(mid)
        src = resolve_source(mid, m, recipe, shell)
        if args.cmd == "build":
            out = args.out.resolve()
            out.mkdir(parents=True, exist_ok=True)
            tree = recipe.build(src, out, shell)
            print(f"built {mid} -> {tree}" if tree else f"{mid}: nothing to build")
            return
        destdir = args.destdir.resolve()
        if hasattr(recipe, "install"):
            recipe.install(src, destdir, shell, args.prefix)
            print(f"installed {mid} system files into {destdir}")
        elif args.with_extension and "extension" in m:
            with tempfile.TemporaryDirectory(prefix=f"elite-{mid}-") as tmp:
                tree = recipe.build(src, Path(tmp), shell)
                target = elite_build.install_extension_tree(tree, destdir, args.prefix)
            print(f"installed {mid} -> {target}")
        else:
            print(f"{mid}: no system files to install")


def main() -> None:
    ap = argparse.ArgumentParser(prog="vendor.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("check-updates")
    c.add_argument("ids", nargs="*")
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("sync")
    s.add_argument("id", help="module id, or all-updates to sync every module with a newer upstream")
    s.add_argument("--to", help="tag or full commit id (default: newest upstream release)")
    s.add_argument("--shell", type=int, help="GNOME major, for modules with per-version releases")
    s.add_argument("--accept-license-change", action="store_true")
    for name in ("verify", "audit"):
        p = sub.add_parser(name)
        p.add_argument("ids", nargs="*")
    b = sub.add_parser("build")
    b.add_argument("id")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--shell", type=int)
    i = sub.add_parser("install")
    i.add_argument("id")
    i.add_argument("--destdir", type=Path, required=True)
    i.add_argument("--shell", type=int)
    i.add_argument("--prefix", default="/usr")
    i.add_argument("--with-extension", action="store_true",
                   help="also install the built extension system-wide (schemas to share/glib-2.0/schemas)")
    args = ap.parse_args()
    handlers = {"list": cmd_list, "check-updates": cmd_check_updates, "sync": cmd_sync,
                "verify": cmd_verify, "audit": cmd_audit,
                "build": cmd_build_install, "install": cmd_build_install}
    try:
        sys.exit(handlers[args.cmd](args) or 0)
    except VendorError as e:
        fail(str(e))
    except subprocess.CalledProcessError as e:
        fail(f"build step failed: {e}")


if __name__ == "__main__":
    main()
