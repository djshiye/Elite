"""Elite's signed publishing: the signer (packaging/elite-sign) run against fake gh, gpg, rpm
and curl, the apt and pacman indexes it builds, and the files and workflows around it.

    python3 -I -m unittest discover -s tests -v

The signer must sign only what the Release workflow built from a commit on main, carry older
releases over only when they are already signed by Dino's key, publish a draft only after every
check passed, and in auto mode keep publishing until the site has it.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import importlib.util
import io
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"
SIGN = PKG / "elite-sign"
FPR = "D49A308168257FDBF9D5AE14BD1AC1C6F56A7252"
# What release.yml uploads and elite-sign signs: elite-gnome51.deb is for GNOME 51 (Ubuntu
# 26.10). GNOME 50 (Ubuntu 26.04, apt/) gets no new packages since 2026-12-19.
ASSETS = ("elite.x86_64.rpm", "elite-gnome51.deb", "elite.pkg.tar.xz")
SHA = "a" * 40
PY = sys.executable


def _load_repo_index():
    spec = importlib.util.spec_from_file_location("repo_index", PKG / "repo_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tar(files: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, data in files.items():
            i = tarfile.TarInfo(name)
            i.size = len(data)
            t.addfile(i, io.BytesIO(data))
    return buf.getvalue()


def _fake_deb(path: Path, version: str, name: str = "elite", arch: str = "all", shell: int = 50):
    control = (f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\n"
               f"Depends: gnome-shell (>= {shell}~), python3\nDescription: x\n").encode()
    members = [("debian-binary", b"2.0\n"), ("control.tar.xz", lzma.compress(_tar({"./control": control}))),
               ("data.tar.xz", lzma.compress(_tar({})))]
    out = b"!<arch>\n"
    for n, data in members:
        out += f"{n:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode() + data
        if len(data) & 1:
            out += b"\n"
    path.write_bytes(out)


def _fake_pkg(path: Path, version: str, arch: str = "any"):
    info = (f"pkgname = elite\npkgbase = elite\npkgver = {version}\npkgdesc = x\n"
            f"arch = {arch}\nsize = 10\ndepend = gnome-shell\ndepend = python\n").encode()
    path.write_bytes(lzma.compress(_tar({".PKGINFO": info})))
    (path.parent / (path.name + ".sig")).write_bytes(b"sig-" + version.encode())


# ---- the repository indexes ----------------------------------------------------------------

class RepoIndex(unittest.TestCase):
    def setUp(self):
        self.ri = _load_repo_index()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_signer_carries_the_same_repo_index(self):
        sign = SIGN.read_text()
        m = re.search(r"REPO_INDEX_PY=\$\(cat <<'REPO_INDEX_EOF'\n(.*?)REPO_INDEX_EOF\n\)", sign, re.S)
        self.assertTrue(m)
        self.assertEqual(m.group(1), (PKG / "repo_index.py").read_text())

    def test_apt_index(self):
        _fake_deb(self.tmp / "elite_0.1.0-1_all.deb", "0.1.0-1")
        _fake_deb(self.tmp / "elite_0.2.0-1_all.deb", "0.2.0-1")
        self.assertEqual(self.ri.deb_info(str(self.tmp / "elite_0.2.0-1_all.deb")), ("elite", "0.2.0-1"))
        self.ri.apt_index(str(self.tmp))
        packages = (self.tmp / "Packages").read_bytes()
        self.assertEqual(gzip.decompress((self.tmp / "Packages.gz").read_bytes()), packages)
        self.assertEqual(packages.count(b"Package: elite"), 2)
        self.assertIn(b"Filename: ./elite_0.2.0-1_all.deb", packages)
        release = (self.tmp / "Release").read_text()
        self.assertIn(f" {hashlib.sha256(packages).hexdigest()} {len(packages)} Packages\n", release)
        # The apt pin names the repository by this Origin.
        self.assertIn("Origin: Elite\n", release)
        self.assertIn("Architectures: all\n", release)
        self.assertIn("Pin: release o=Elite", (PKG / "deb/elite.pref").read_text())

    def test_arch_db_has_only_the_newest_with_its_signature(self):
        for v in ("0.1.0-1", "0.9.0-1", "0.10.0-1"):
            _fake_pkg(self.tmp / f"elite-{v}-any.pkg.tar.xz", v)
        self.ri.arch_db(str(self.tmp), "elite")
        with tarfile.open(self.tmp / "elite.db") as t:
            names = t.getnames()
            desc = t.extractfile("elite-0.10.0-1/desc").read().decode()
        self.assertEqual(names, ["elite-0.10.0-1", "elite-0.10.0-1/desc"])
        self.assertIn("%FILENAME%\nelite-0.10.0-1-any.pkg.tar.xz\n", desc)
        self.assertIn(f"%PGPSIG%\n{base64.b64encode(b'sig-0.10.0-1').decode()}\n", desc)
        self.assertIn("%DEPENDS%\ngnome-shell\npython\n", desc)

    def test_apt_index_lists_every_architecture_and_meta_reads_the_gnome_major(self):
        _fake_deb(self.tmp / "elite_0.1.0-1_all.deb", "0.1.0-1")
        _fake_deb(self.tmp / "elite_0.2.0-1_amd64.deb", "0.2.0-1", arch="amd64", shell=51)
        self.assertEqual(self.ri.deb_meta(str(self.tmp / "elite_0.2.0-1_amd64.deb")),
                         ("elite", "0.2.0-1", "amd64", "51"))
        self.ri.apt_index(str(self.tmp))
        self.assertIn("Architectures: all amd64\n", (self.tmp / "Release").read_text())
        _fake_pkg(self.tmp / "elite-0.2.0-1-x86_64.pkg.tar.xz", "0.2.0-1", arch="x86_64")
        self.assertEqual(self.ri.pkg_meta(str(self.tmp / "elite-0.2.0-1-x86_64.pkg.tar.xz")),
                         ("elite", "0.2.0-1", "x86_64"))

    def test_bad_names_are_refused(self):
        _fake_deb(self.tmp / "x.deb", "1.0; rm -rf /")
        with self.assertRaises(SystemExit):
            self.ri.deb_info(str(self.tmp / "x.deb"))


# ---- the signer, against fake tools -------------------------------------------------------

FAKES = {
    "gh": r'''
import os, shutil, sys
F = os.environ["FAKE"]; a = sys.argv[1:]
open(f"{F}/gh.log", "a").write(" ".join(a) + "\n")
def rd(name, default=""):
    p = f"{F}/{name}"
    return open(p).read() if os.path.exists(p) else default
def opt(name):
    return a[a.index(name) + 1] if name in a else None
rel = f"{F}/releases"
if a[:2] == ["auth", "status"]: sys.exit(0)
if a[:2] == ["attestation", "verify"]:
    if "--help" in a: sys.exit(0)
    ref, ident = opt("--source-ref"), opt("--cert-identity")
    ok = (os.path.basename(a[2]) in rd("attested").split()
          and opt("--repo") == "djshiye/Elite" and opt("--source-digest") == rd("tagsha").strip()
          and ident == f"https://github.com/djshiye/Elite/.github/workflows/release.yml@{ref}"
          and ref == rd("attest_ref", ref) and "--deny-self-hosted-runners" in a)
    sys.exit(0 if ok else 1)
if a[0] == "api":
    path = [x for x in a[1:] if x.startswith("repos/")][0]
    if "/contents/packaging/elite-sign" in path:
        # The signer as it is in one commit: tests put it in signer-at-<commit>. Nothing else,
        # main included, has one to give.
        src = "signer-at-" + path.split("?ref=")[1]
        if not os.path.exists(f"{F}/{src}"): sys.exit(1)
        sys.stdout.write(rd(src)); sys.exit(0)
    if "/contents/packaging/" in path: print("PUBLIC KEY"); sys.exit(0)
    if "/contents/install.sh" in path:      # main's install.sh: tests that retire a key put it in "install.sh"
        print(rd("install.sh") if os.path.exists(f"{F}/install.sh") else 'RETIRED=""'); sys.exit(0)
    if "/git/ref/tags/" in path: print("commit " + rd("tagsha").strip()); sys.exit(0)
    if "/compare/main..." in path:
        assert path.endswith("..." + rd("tagsha").strip()), path
        print(rd("compare", "behind").strip()); sys.exit(0)
    # The repository itself: what the signer asks to tell "GitHub does not answer" from "no provenance".
    if path == "repos/djshiye/Elite": sys.exit(1 if os.path.exists(f"{F}/github-down") else 0)
    sys.exit(1)
def newest_first():
    return sorted(os.listdir(rel), key=lambda t: [int(x) for x in t[1:].split(".")], reverse=True)
def drafts():
    return rd("drafts").split()
if a[:2] == ["release", "view"]:
    tags = sorted(os.listdir(rel), key=lambda t: [int(x) for x in t[1:].split(".")])
    if "isDraft" in a:
        print("true" if a[2] in drafts() else "false"); sys.exit(0)
    if "assets" in a:
        print("\n".join(sorted(os.listdir(f"{rel}/{a[2]}")))); sys.exit(0)
    print(tags[-1]); sys.exit(0)
if a[:2] == ["release", "list"]:
    # What `--json tagName,isDraft -q '.[] | "\\(.tagName) \\(.isDraft)"'` prints, newest first;
    # a plain `gh release view` and `--exclude-drafts` never show a draft.
    assert "--json" in a and "--exclude-drafts" not in a
    rows = [f"{t} {'true' if t in drafts() else 'false'}" for t in newest_first()]
    print("\n".join(rows[:int(opt("--limit"))])); sys.exit(0)
if a[:2] == ["release", "edit"]:
    assert a[2] in drafts() and "--draft=false" in a, a
    open(f"{F}/drafts", "w").write(" ".join(t for t in drafts() if t != a[2])); sys.exit(0)
if a[:2] == ["release", "download"]:
    src = f"{rel}/{a[2]}/{opt('-p')}"
    if not os.path.exists(src): sys.exit(1)
    shutil.copy(src, opt("-D")); sys.exit(0)
if a[:2] == ["release", "upload"]:
    os.makedirs(f"{F}/uploaded", exist_ok=True); shutil.copy(a[3], f"{F}/uploaded/"); sys.exit(0)
if a[:2] == ["workflow", "run"]:
    open(f"{F}/workflow_runs", "a").write(" ".join(a) + "\n"); sys.exit(0)
if a[:2] == ["run", "list"]:
    print(rd("runs").strip()); sys.exit(0)
sys.exit(f"fake gh: unexpected {a}")
''',
    "gpg": r'''
import os, sys
F = os.environ["FAKE"]; a = sys.argv[1:]; FPR = "{FPR}"
if "--list-secret-keys" in a:
    print(f"sec:u:4096:1:BD1AC1C6F56A7252:1::::::scESC:\nfpr:::::::::{FPR}:"); sys.exit(0)
if "show-only" in a:
    print(f"pub:-:4096:1:BD1AC1C6F56A7252:1::::::scESC:\nfpr:::::::::{FPR}:"); sys.exit(0)
if "--dearmor" in a:
    sys.stdout.write(sys.stdin.read()); sys.exit(0)
if "--detach-sign" in a or "--clearsign" in a:
    out = a[a.index("-o") + 1] if "-o" in a else a[-1] + ".asc"
    open(f"{F}/signed.log", "a").write(os.path.basename(a[-1]) + "\n")
    open(out, "w").write("SIG\n"); sys.exit(0)
sys.exit(f"fake gpg: unexpected {a}")
'''.replace("{FPR}", FPR),
    "gpgv": r'''
import sys
a = sys.argv[1:]
if "--status-fd" in a: del a[a.index("--status-fd"):a.index("--status-fd") + 2]
files = [x for x in a if not x.startswith("--") and "main.gpg" not in x]
sig = open(files[0]).read()
if "OTHER KEY" in sig:      # a good signature, of a key this keyring does not have
    print("[GNUPG:] ERRSIG 0123456789ABCDEF 1 10 00 1798033393 9 -\n[GNUPG:] NO_PUBKEY 0123456789ABCDEF")
    sys.exit(2)
sys.exit(1 if "BAD" in sig else 0)
''',
    "rpmsign": r'''
import os, sys
F = os.environ["FAKE"]
for p in sys.argv[1:]:
    if p.endswith(".rpm"):
        open(f"{F}/rpmsign.log", "a").write(os.path.basename(p) + "\n")
        open(p, "a").write("SIGNED\n")
''',
    "rpmkeys": r'''
import sys
a = sys.argv[1:]
if "--import" in a: sys.exit(0)
sys.exit(0 if "SIGNED" in open(a[-1]).read() else 1)
''',
    "rpm": r'''
import sys
a = sys.argv[1:]
lines = [ln for p in [x for x in a if x.endswith(".rpm")] for ln in open(p).read().split("\n")]
for flag in ("--requires", "--obsoletes"):
    if flag in a:
        for ln in lines:
            if ln.startswith(flag[2:] + ": "):
                print("\n".join(ln.split(": ", 1)[1].split()))
        sys.exit(0)
name, ver, rel, arch = lines[0].split()
fmt = a[a.index("--qf") + 1].replace("\\n", "\n")
sys.stdout.write(fmt.replace("%{name}", name).replace("%{version}", ver).replace("%{release}", rel)
                 .replace("%{arch}", arch))
''',
    "createrepo_c": r'''
import os, sys
d = sys.argv[-1]; os.makedirs(f"{d}/repodata", exist_ok=True)
open(f"{d}/repodata/repomd.xml", "w").write(" ".join(sorted(n for n in os.listdir(d) if n.endswith(".rpm"))))
''',
    "curl": r'''
import os, sys
F = os.environ["FAKE"]
p = f"{F}/site_version"
if not os.path.exists(p): sys.exit(22)
sys.stdout.write(open(p).read())
''',
    "notify-send": r'''
import os, sys
open(os.environ["FAKE"] + "/notify.log", "a").write(sys.argv[-2] + " | " + sys.argv[-1] + "\n")
''',
}


def _rpm(path: Path, ver: str, signed=False, name="elite", arch="noarch", requires="", obsoletes=""):
    path.write_text(f"{name} {ver} 1.fc44 {arch}\n" + (f"requires: {requires}\n" if requires else "")
                    + (f"obsoletes: {obsoletes}\n" if obsoletes else "") + ("SIGNED\n" if signed else ""))


def _add_release(fake: Path, tag: str, files: dict):
    d = fake / "releases" / tag
    d.mkdir(parents=True)
    sums = []
    for name, src in files.items():
        data = src.read_bytes() if isinstance(src, Path) else src
        (d / name).write_bytes(data)
        if name != "elite-repo.tar.gz":
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
    (d / "SHA256SUMS").write_text("\n".join(sums) + "\n")


def _new_release(tmp: Path, fake: Path, ver: str):
    """A release as release.yml makes it: the three packages under fixed names, plus SHA256SUMS."""
    src = tmp / f"src-{ver}"
    src.mkdir()
    _rpm(src / "e.rpm", ver, arch="x86_64")
    _fake_deb(src / "e51.deb", f"{ver}-1", arch="amd64", shell=51)
    _fake_pkg(src / "e.pkg.tar.xz", f"{ver}-1", arch="x86_64")
    _add_release(fake, f"v{ver}", {"elite.x86_64.rpm": src / "e.rpm",
                                   "elite-gnome51.deb": src / "e51.deb", "elite.pkg.tar.xz": src / "e.pkg.tar.xz"})


def _old_bundle(tmp: Path) -> bytes:
    """The signed repository published with 0.2.0: 0.2.0 and 0.1.0, with parts of 0.1.0 tampered
    with after signing (those must not be carried over)."""
    site = tmp / "oldsite"
    for d in ("rpms/repodata", "apt/gnome51", "arch"):
        (site / d).mkdir(parents=True)
    _rpm(site / "rpms/elite-0.2.0-1.fc44.noarch.rpm", "0.2.0", signed=True)
    _rpm(site / "rpms/elite-0.1.0-1.fc44.noarch.rpm", "0.1.0", signed=True)
    _rpm(site / "rpms/elite-0.0.9-1.fc44.noarch.rpm", "0.0.9", signed=True)        # out of the window
    _rpm(site / "rpms/evil-0.1.0-1.fc44.noarch.rpm", "0.1.0", signed=True, name="evil")
    (site / "rpms/repodata/repomd.xml").write_text("old")
    _fake_deb(site / "apt/elite_0.2.0-1_all.deb", "0.2.0-1")
    _fake_deb(site / "apt/elite_0.1.0-1_all.deb", "0.1.0-1")
    _load_repo_index().apt_index(str(site / "apt"))
    (site / "apt/Release.gpg").write_text("SIG\n")
    _fake_deb(site / "apt/elite_0.1.0-1_all.deb", "0.1.0-1+evil")                 # changed after signing
    _fake_deb(site / "apt/gnome51/elite_0.2.0-1_amd64.deb", "0.2.0-1", arch="amd64", shell=51)
    _fake_deb(site / "apt/gnome51/elite_0.1.0-1_amd64.deb", "0.1.0-1", arch="amd64", shell=50)  # wrong GNOME
    _load_repo_index().apt_index(str(site / "apt/gnome51"))
    (site / "apt/gnome51/Release.gpg").write_text("SIG\n")
    _fake_pkg(site / "arch/elite-0.2.0-1-any.pkg.tar.xz", "0.2.0-1")
    _fake_pkg(site / "arch/elite-0.1.0-1-any.pkg.tar.xz", "0.1.0-1")
    (site / "arch/elite-0.1.0-1-any.pkg.tar.xz.sig").write_text("BAD\n")           # bad signature
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for d in ("rpms", "apt", "arch"):
            t.add(site / d, arcname=d)
    return buf.getvalue()


def _read_bytes(p: Path) -> bytes:
    return p.read_bytes()


def _read(p: Path) -> str:
    return p.read_text() if p.exists() else ""


@unittest.skipUnless(all(map(shutil.which, ("bash", "tar", "sha256sum"))), "needs bash, tar, sha256sum")
class Signer(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        fake, bin_, conf = tmp / "fake", tmp / "bin", tmp / "config"
        fake.mkdir()
        bin_.mkdir()
        (conf / "elite-signing").mkdir(parents=True)
        (conf / "elite-signing/key-fingerprint").write_text(FPR + "\n")
        for name, body in FAKES.items():
            p = bin_ / name
            p.write_text(f"#!{PY}\n{body}")
            p.chmod(0o755)
        (fake / "tagsha").write_text(SHA + "\n")
        for v in ("0.1.0", "0.2.0", "0.3.0"):
            _new_release(tmp, fake, v)
        (fake / "releases/v0.2.0/elite-repo.tar.gz").write_bytes(_old_bundle(tmp))
        (fake / "attested").write_text(" ".join(ASSETS))
        self.env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", FAKE=str(fake),
                        XDG_CONFIG_HOME=str(conf), XDG_RUNTIME_DIR=str(tmp), HOME=str(tmp))
        self.fake, self.conf, self.tmp = fake, conf / "elite-signing", tmp

    def run_sign(self, *args):
        return subprocess.run(["bash", str(SIGN), *args], env=self.env, capture_output=True, text=True,
                              timeout=60, check=False)

    def calls(self):
        return _read(self.fake / "gh.log").splitlines()

    def test_signs_only_the_attested_release_and_carries_over_only_signed_packages(self):
        r = self.run_sign("v0.3.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        # Only the new release's package was signed; the older ones were not signed again.
        self.assertEqual(_read(self.fake / "rpmsign.log").split(), ["elite-0.3.0-1.fc44.x86_64.rpm"])
        with tarfile.open(self.fake / "uploaded/elite-repo.tar.gz") as t:
            names = set(t.getnames())
        for n in ("rpms/elite-0.3.0-1.fc44.x86_64.rpm", "rpms/elite-0.2.0-1.fc44.noarch.rpm",
                  "rpms/elite-0.1.0-1.fc44.noarch.rpm", "rpms/repodata/repomd.xml.asc",
                  "apt/elite_0.2.0-1_all.deb", "apt/InRelease",
                  "apt/gnome51/elite_0.3.0-1_amd64.deb", "apt/gnome51/elite_0.2.0-1_amd64.deb",
                  "apt/gnome51/InRelease", "apt/gnome51/Release.gpg",
                  "arch/elite-0.3.0-1-x86_64.pkg.tar.xz", "arch/elite-0.2.0-1-any.pkg.tar.xz",
                  "arch/elite.db", "arch/elite.db.sig"):
            self.assertIn(n, names)
        # Another package, outside the window, changed after signing, or a bad signature: left out.
        for n in ("rpms/evil-0.1.0-1.fc44.noarch.rpm", "rpms/elite-0.0.9-1.fc44.noarch.rpm",
                  "apt/elite_0.1.0-1_all.deb", "apt/gnome51/elite_0.1.0-1_amd64.deb",
                  "arch/elite-0.1.0-1-any.pkg.tar.xz"):
            self.assertNotIn(n, names)
        log = "\n".join(self.calls())
        self.assertGreaterEqual(log.count("attestation verify"), 4)
        self.assertIn(f"--source-digest {SHA}", log)
        self.assertIn("workflow run repo.yml --repo djshiye/Elite --ref main -f tag=v0.3.0",
                      _read(self.fake / "workflow_runs"))

    def _resign_old_bundle(self, sig: str, drop_frozen=False):
        """The repository published with 0.2.0 again, as another key would have signed it (or with no
        folder for GNOME 50 at all)."""
        old = self.fake / "releases/v0.2.0/elite-repo.tar.gz"
        site = self.tmp / "resigned"
        with tarfile.open(old) as t:
            t.extractall(site, filter="data")
        for f in ("apt/Release.gpg", "apt/gnome51/Release.gpg"):
            (site / f).write_text(sig)
        for p in site.glob("arch/*.sig"):
            p.write_text(sig)
        for p in site.glob("rpms/*.rpm"):
            p.write_text(p.read_text().replace("SIGNED\n", ""))      # rpmkeys: not signed by the key on main
        if drop_frozen:
            for p in (site / "apt").iterdir():
                if p.is_file():
                    p.unlink()
        with tarfile.open(old, "w:gz") as t:
            for d in ("rpms", "apt", "arch"):
                t.add(site / d, arcname=d)

    def test_after_a_change_of_key_the_release_goes_out_and_the_folder_for_gnome_50_ends(self):
        # docs/SIGNING.md, "Stolen or lost key": everything before was signed by the key that is gone,
        # and install.sh on main lists that key as retired.
        self._resign_old_bundle("OTHER KEY\n")
        (self.fake / "install.sh").write_text('FPR="x"\nRETIRED="' + "A" * 24 + '0123456789ABCDEF"\n')
        r = self.run_sign("v0.3.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("No folder for GNOME 50", r.stdout)
        with tarfile.open(self.fake / "uploaded/elite-repo.tar.gz") as t:
            names = set(t.getnames())
        # Only this release, signed by today's key; nothing that the key before signed is carried over.
        self.assertEqual({n for n in names if n.endswith((".rpm", ".deb", ".pkg.tar.xz"))},
                         {"rpms/elite-0.3.0-1.fc44.x86_64.rpm", "apt/gnome51/elite_0.3.0-1_amd64.deb",
                          "arch/elite-0.3.0-1-x86_64.pkg.tar.xz"})
        self.assertIn("apt/gnome51/InRelease", names)
        self.assertEqual({n for n in names if n.startswith("apt/") and not n.startswith("apt/gnome51")}, set())

    def test_a_signature_by_a_key_that_main_does_not_retire_ends_nothing(self):
        # Somebody else's key on the index of the release before is not a change of key: only install.sh
        # on main says which keys are retired.
        self._resign_old_bundle("OTHER KEY\n")
        for main_says in (None, 'RETIRED=""\n', 'RETIRED="' + "B" * 40 + '"\n'):
            if main_says:
                (self.fake / "install.sh").write_text(main_says)
            r = self.run_sign("v0.3.0")
            self.assertNotEqual(r.returncode, 0, main_says)
            self.assertIn("has no Ubuntu package for apt", r.stderr + r.stdout)
            self.assertFalse((self.fake / "uploaded").exists())

    def test_the_folder_for_gnome_50_stays_ended_in_the_releases_after(self):
        self._resign_old_bundle("SIG\n", drop_frozen=True)
        r = self.run_sign("v0.3.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        with tarfile.open(self.fake / "uploaded/elite-repo.tar.gz") as t:
            names = set(t.getnames())
        self.assertIn("apt/gnome51/elite_0.2.0-1_amd64.deb", names)     # the same key: carried over as ever
        self.assertEqual({n for n in names if n.startswith("apt/") and not n.startswith("apt/gnome51")}, set())

    def test_it_stays_ended_only_when_todays_key_signed_the_folder_for_gnome_51(self):
        self._resign_old_bundle("BAD\n", drop_frozen=True)
        r = self.run_sign("v0.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("has no Ubuntu package for apt", r.stderr + r.stdout)
        self.assertFalse((self.fake / "uploaded").exists())

    def test_the_folder_for_gnome_50_is_not_dropped_for_any_other_reason(self):
        # Its index was changed after signing (not: signed by another key), or the repository before
        # can't be fetched: the release stops, as before.
        self._resign_old_bundle("BAD\n")
        r = self.run_sign("v0.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("has no Ubuntu package for apt", r.stderr + r.stdout)
        self.assertFalse((self.fake / "uploaded").exists())
        (self.fake / "releases/v0.2.0/elite-repo.tar.gz").unlink()
        r = self.run_sign("v0.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("has no Ubuntu package for apt", r.stderr + r.stdout)

    def test_an_older_elite_that_obsoletes_what_the_new_one_needs_is_not_kept(self):
        # Elite 0.1 obsoleted the module packages that Elite 0.2 depends on: kept in the repository,
        # dnf would "downgrade" to it and take the modules away.
        src = self.fake / "releases/v0.3.0/elite.x86_64.rpm"
        _rpm(src, "0.3.0", arch="x86_64", requires="clipperino spawn gnome-shell")
        d = self.fake / "releases/v0.3.0"
        (d / "SHA256SUMS").write_text("\n".join(
            f"{hashlib.sha256((d / n).read_bytes()).hexdigest()}  {n}"
            for n in sorted(os.listdir(d)) if n not in ("SHA256SUMS", "elite-repo.tar.gz")) + "\n")
        site = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, site)
        with tarfile.open(fileobj=io.BytesIO(_read_bytes(self.fake / "releases/v0.2.0/elite-repo.tar.gz"))) as t:
            t.extractall(site, filter="data")
        _rpm(site / "rpms/elite-0.2.0-1.fc44.noarch.rpm", "0.2.0", signed=True, obsoletes="clipperino clipped")
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            for n in ("rpms", "apt", "arch"):
                t.add(site / n, arcname=n)
        (self.fake / "releases/v0.2.0/elite-repo.tar.gz").write_bytes(buf.getvalue())
        r = self.run_sign("v0.3.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("Not kept (it replaces what v0.3.0 needs: clipperino): elite-0.2.0-1.fc44.noarch.rpm",
                      r.stdout + r.stderr)
        with tarfile.open(self.fake / "uploaded/elite-repo.tar.gz") as t:
            names = set(t.getnames())
        self.assertIn("rpms/elite-0.3.0-1.fc44.x86_64.rpm", names)
        self.assertIn("rpms/elite-0.1.0-1.fc44.noarch.rpm", names)      # obsoletes nothing it needs
        self.assertNotIn("rpms/elite-0.2.0-1.fc44.noarch.rpm", names)
        self.assertIn("apt/gnome51/elite_0.2.0-1_amd64.deb", names)     # apt never downgrades: kept

    def test_a_draft_is_published_only_after_it_is_signed_and_uploaded(self):
        (self.fake / "drafts").write_text("v0.3.0")
        r = self.run_sign("v0.3.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        calls = self.calls()
        pos = {k: next(i for i, c in enumerate(calls) if c.startswith(k)) for k in
               ("attestation verify", "release upload", "release edit", "workflow run repo.yml")}
        self.assertLess(pos["attestation verify"], pos["release upload"])
        self.assertLess(pos["release upload"], pos["release edit"])
        self.assertLess(pos["release edit"], pos["workflow run repo.yml"])
        self.assertIn("release edit v0.3.0 --repo djshiye/Elite --draft=false", calls)

    def test_the_newest_release_is_the_default_even_as_a_draft(self):
        (self.fake / "drafts").write_text("v0.3.0")
        self.assertEqual(self.run_sign().returncode, 0)
        self.assertIn("release edit v0.3.0", "\n".join(self.calls()))

    def test_nothing_is_signed_without_build_provenance(self):
        for missing in ASSETS:
            with self.subTest(missing=missing):
                for f in ("rpmsign.log", "signed.log", "gh.log"):
                    (self.fake / f).unlink(missing_ok=True)
                (self.fake / "drafts").write_text("v0.3.0")
                kept = [n for n in ASSETS if n != missing]
                (self.fake / "attested").write_text(" ".join(kept))
                r = self.run_sign("v0.3.0")
                self.assertEqual(r.returncode, 3, r.stderr)
                self.assertIn("NOT signed", r.stderr)
                self.assertIn(missing, r.stderr)
                self.assertFalse((self.fake / "rpmsign.log").exists())
                self.assertFalse((self.fake / "signed.log").exists())
                self.assertFalse((self.fake / "uploaded").exists())
                self.assertFalse((self.fake / "workflow_runs").exists())
                self.assertFalse(any(c.startswith("release edit") for c in self.calls()))

    def test_nothing_is_signed_when_the_tag_is_not_on_main(self):
        for status in ("ahead", "diverged", ""):
            with self.subTest(status=status):
                (self.fake / "gh.log").unlink(missing_ok=True)
                (self.fake / "compare").write_text(status + "\n")
                r = self.run_sign("v0.3.0")
                self.assertEqual(r.returncode, 3)
                self.assertIn("is not on main", r.stderr)
                self.assertNotIn("release download", _read(self.fake / "gh.log"))
                self.assertFalse((self.fake / "rpmsign.log").exists())

    def test_a_package_missing_from_the_release_stops_it(self):
        sums = self.fake / "releases/v0.3.0/SHA256SUMS"
        kept = [line for line in sums.read_text().splitlines() if "elite-gnome51.deb" not in line]
        sums.write_text("".join(line + "\n" for line in kept))
        r = self.run_sign("v0.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("elite-gnome51.deb", r.stderr)
        self.assertFalse((self.fake / "uploaded").exists())

    def test_a_package_for_the_wrong_gnome_stops_it(self):
        rel = self.fake / "releases/v0.3.0"
        # A GNOME 50 build where the GNOME 51 one should be: GNOME 50 gets nothing new.
        _fake_deb(rel / "elite-gnome51.deb", "0.3.0-1", arch="amd64", shell=50)
        sums = "".join(f"{hashlib.sha256((rel / n).read_bytes()).hexdigest()}  {n}\n" for n in ASSETS)
        (rel / "SHA256SUMS").write_text(sums)
        r = self.run_sign("v0.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("built for GNOME 50, not GNOME 51", r.stderr)
        self.assertFalse((self.fake / "uploaded").exists())

    def test_auto_signs_then_says_published_once(self):
        (self.fake / "drafts").write_text("v0.3.0")
        (self.fake / "site_version").write_text("0.2.0-1\n")
        self.assertEqual(self.run_sign("auto").returncode, 0)
        last = _read(self.fake / "notify.log").splitlines()[-1]
        self.assertTrue(last.startswith("Elite 0.3.0 is signed, publishing it now"))
        (self.fake / "releases/v0.3.0/elite-repo.tar.gz").write_bytes(b"x")
        (self.fake / "runs").write_text("completed\n")
        (self.fake / "site_version").write_text("0.3.0-1\n")
        self.assertEqual(self.run_sign("auto").returncode, 0)
        self.assertTrue(_read(self.fake / "notify.log").splitlines()[-1].startswith("Elite 0.3.0 is published"))
        self.assertEqual(self.run_sign("auto").returncode, 0)
        self.assertEqual(len(_read(self.fake / "notify.log").splitlines()), 2)

    # ---- the signer updates itself, only from a release it has checked ----

    def own_signer(self, came_with="v0.2.0"):
        """A copy of the signer as it sits on a PC (never the repository's own file), which came
        with the release `came_with`. Returns (its path, its text, a function that runs `auto`)."""
        own = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, own)
        signer = own / "elite-sign"
        shutil.copy(SIGN, signer)
        if came_with:
            (self.conf / "signer-release").write_text(came_with + "\n")
        self.published("0.3.0")

        def auto(**env):
            return subprocess.run(["bash", str(signer), "auto"], env={**self.env, **env}, capture_output=True,
                                  text=True, timeout=120, check=False)
        return signer, signer.read_text(), auto

    def published(self, ver):
        """Release `ver` is signed and on the site: a run has nothing to sign."""
        if not (self.fake / f"releases/v{ver}").exists():
            _new_release(self.tmp, self.fake, ver)
        (self.fake / f"releases/v{ver}/elite-repo.tar.gz").write_bytes(b"x")
        (self.fake / "site_version").write_text(f"{ver}-1\n")

    def a_draft(self, ver="0.3.0"):
        """Release `ver` waits to be signed."""
        (self.fake / f"releases/v{ver}/elite-repo.tar.gz").unlink(missing_ok=True)
        (self.fake / "drafts").write_text(f"v{ver}")
        (self.fake / "site_version").write_text("0.2.0-1\n")

    AFTER_UPDATE = '    self_update "$tag" "$assets" || settled=$?\n'

    def newer_signer(self, original: str, mark="ran") -> str:
        """The signer with a change in it, as the newest release's commit has it."""
        newer = original.replace(self.AFTER_UPDATE, self.AFTER_UPDATE + f'    echo {mark} >> "$FAKE/newer-ran"\n', 1)
        self.assertNotEqual(newer, original)
        (self.fake / f"signer-at-{SHA}").write_text(newer)
        return newer

    def signer_calls(self):
        return [c for c in self.calls() if "/contents/packaging/elite-sign" in c]

    def notes(self):
        return _read(self.fake / "notify.log").splitlines()

    def test_the_signer_comes_with_a_checked_release_and_never_from_main(self):
        signer, original, auto = self.own_signer()
        newer = self.newer_signer(original)
        was = signer.stat().st_ino
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), newer)
        self.assertTrue(os.access(signer, os.X_OK))
        self.assertNotEqual(signer.stat().st_ino, was)       # a new file took its name: nothing was written over
        self.assertEqual(_read(self.fake / "newer-ran"), "ran\n")                 # it took over, once
        self.assertEqual(_read(self.conf / "signer-release"), "v0.3.0\n")
        self.assertEqual(_read(self.conf / "signer-before"), original)           # the way back
        self.assertEqual(oct((self.conf / "signer-before").stat().st_mode & 0o777), "0o600")
        note = _read(self.fake / "notify.log")
        self.assertIn("Elite: the signer updated itself | It now runs the one that came with Elite 0.3.0.", note)
        self.assertIn("https://github.com/djshiye/Elite/commits/v0.3.0/packaging/elite-sign", note)
        self.assertEqual([p.name for p in signer.parent.iterdir()], ["elite-sign"])   # no temporary file left
        self.assertEqual(sorted(p.name for p in self.tmp.glob("elite-sign.*")), [])   # nor a work folder
        # It asked for the signer of the release's own commit, and for no other (once itself, once
        # the new copy, to show that it can).
        self.assertEqual(len(self.signer_calls()), 2)
        for call in self.signer_calls():
            self.assertIn(f"contents/packaging/elite-sign?ref={SHA}", call)
        # Checked first, the way a release is checked before it is signed: on main, every package.
        calls = self.calls()
        before = calls[:calls.index(self.signer_calls()[0])]
        self.assertTrue(any(f"compare/main...{SHA}" in c for c in before))
        for name in ASSETS:
            self.assertTrue(any(c.startswith("attestation verify") and f"/{name} " in c for c in before), name)
        # The next run has nothing more to ask.
        (self.fake / "gh.log").unlink()
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(self.signer_calls(), [])
        self.assertEqual(_read(self.fake / "newer-ran"), "ran\nran\n")

    def test_the_new_copy_updates_itself_again_with_the_next_release(self):
        signer, original, auto = self.own_signer()
        self.newer_signer(original, "second")
        self.assertEqual(auto().returncode, 0)
        self.published("0.4.0")
        third = self.newer_signer(original, "third")
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), third)
        self.assertEqual(_read(self.conf / "signer-release"), "v0.4.0\n")
        self.assertEqual(_read(self.fake / "newer-ran"), "second\nthird\n")

    def test_release_ten_is_newer_than_release_nine(self):
        signer, original, auto = self.own_signer(came_with="v0.9.0")
        self.published("0.10.0")
        newer = self.newer_signer(original)
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), newer)
        self.assertEqual(_read(self.conf / "signer-release"), "v0.10.0\n")

    def test_a_change_that_is_only_on_main_does_not_reach_the_pc(self):
        signer, original, auto = self.own_signer(came_with="v0.3.0")
        on_main = original.replace("cmd_auto() {", 'cmd_auto() {\n    echo main >> "$FAKE/newer-ran"', 1)
        (self.fake / "signer-at-main").write_text(on_main)
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), original)
        self.assertEqual(self.signer_calls(), [])
        self.assertFalse((self.fake / "newer-ran").exists())

    def test_the_first_run_notes_the_newest_release_once_it_is_checked_and_takes_nothing(self):
        # A PC that got this signer from main (the signers before this one did): the newest
        # release may hold an older signer, and must not bring it back.
        signer, original, auto = self.own_signer(came_with=None)
        self.newer_signer(original)
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), original)
        self.assertEqual(_read(self.conf / "signer-release"), "v0.3.0\n")
        self.assertEqual(self.signer_calls(), [])
        self.assertEqual(self.notes(), [])
        self.assertTrue(any(c.startswith("attestation verify") for c in self.calls()))    # checked, then noted

    def test_nothing_unchecked_is_ever_noted(self):
        # A release nobody built, with a high number: an empty one, and one made of the real
        # files of an older release. Noted, either would keep every real release from counting as newer.
        def empty(tag):
            (self.fake / "releases" / tag).mkdir()

        def old_files_under_a_new_name(tag):
            shutil.copytree(self.fake / "releases/v0.1.0", self.fake / "releases" / tag)

        for came_with in (None, "v0.2.0", ""):
            for make in (empty, old_files_under_a_new_name):
                with self.subTest(came_with=came_with, make=make.__name__):
                    self.setUp()
                    signer, original, auto = self.own_signer(came_with=came_with)
                    if came_with == "":
                        (self.conf / "signer-release").write_text("")          # cut short while it was written
                    self.newer_signer(original)
                    make("v9.0.0")
                    auto()
                    self.assertEqual(signer.read_text(), original)
                    self.assertEqual(_read(self.conf / "signer-release").strip(), came_with or "")
                    self.assertEqual(self.signer_calls(), [])
                    # The made-up release is taken away again: the real one counts.
                    shutil.rmtree(self.fake / "releases/v9.0.0")
                    for f in self.conf.glob("auto-failed-*"):
                        f.unlink()
                    self.assertEqual(auto().returncode, 0)
                    self.assertEqual(_read(self.conf / "signer-release"), "v0.3.0\n")

    def test_old_files_under_a_new_name_are_named_as_such(self):
        signer, original, auto = self.own_signer()
        shutil.copytree(self.fake / "releases/v0.1.0", self.fake / "releases/v9.0.0")
        self.assertEqual(auto().returncode, 1)
        self.assertEqual(self.notes(), ["Elite 9.0.0 was NOT signed | "
                                        "elite.x86_64.rpm of v9.0.0 is version 0.1.0, not 9.0.0."])
        self.assertFalse((self.fake / "rpmsign.log").exists())

    def test_no_going_back_to_the_signer_of_an_older_release(self):
        signer, original, auto = self.own_signer(came_with="v0.4.0")
        self.newer_signer(original)
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), original)
        self.assertEqual(_read(self.conf / "signer-release"), "v0.4.0\n")
        self.assertEqual(self.signer_calls(), [])

    def test_the_same_signer_in_a_newer_release_is_noted_without_a_swap(self):
        signer, original, auto = self.own_signer()
        (self.fake / f"signer-at-{SHA}").write_text(original)
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), original)
        self.assertEqual(_read(self.conf / "signer-release"), "v0.3.0\n")
        self.assertFalse((self.conf / "signer-before").exists())
        self.assertEqual(self.notes(), [])

    def test_a_release_that_is_still_being_put_together_waits(self):
        signer, original, auto = self.own_signer()
        self.newer_signer(original)
        self.a_draft()
        (self.fake / "releases/v0.3.0/SHA256SUMS").unlink()
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), original)
        self.assertFalse(any("compare/main" in c for c in self.calls()))
        self.assertEqual(self.notes(), [])

    def test_the_copy_that_just_took_over_does_not_look_again_in_the_same_run(self):
        signer, original, auto = self.own_signer()
        self.newer_signer(original)
        self.assertEqual(auto(SIGN_SELF_UPDATED="1").returncode, 0)
        self.assertEqual(signer.read_text(), original)
        self.assertEqual(self.signer_calls(), [])

    def test_no_signer_from_a_release_that_fails_the_checks(self):
        def not_on_main():
            (self.fake / "compare").write_text("ahead")

        def one_package_without_provenance():
            (self.fake / "attested").write_text(" ".join(ASSETS[:-1]))

        def built_from_another_commit():
            (self.fake / "attest_ref").write_text("refs/heads/other")

        def a_package_changed_after_the_build():
            with (self.fake / "releases/v0.3.0" / ASSETS[0]).open("ab") as f:
                f.write(b"more")

        def a_path_in_the_checksum_list():
            with (self.fake / "releases/v0.3.0/SHA256SUMS").open("a") as f:
                f.write("0" * 64 + "  ../x\n")

        def an_empty_checksum_list():
            (self.fake / "releases/v0.3.0/SHA256SUMS").write_text("")

        def a_file_in_the_list_that_nobody_built():
            extra = self.fake / "releases/v0.3.0/notes.txt"
            extra.write_text("hello")
            with (self.fake / "releases/v0.3.0/SHA256SUMS").open("a") as f:
                f.write(f"{hashlib.sha256(b'hello').hexdigest()}  notes.txt\n")

        def no_rpm_to_say_which_version():
            rel = self.fake / "releases/v0.3.0"
            (rel / "SHA256SUMS").write_text("".join(
                ln + "\n" for ln in (rel / "SHA256SUMS").read_text().splitlines() if not ln.endswith(".rpm")))

        def no_signer_in_that_commit():
            (self.fake / f"signer-at-{SHA}").unlink()

        for wrong in (not_on_main, one_package_without_provenance, built_from_another_commit,
                      a_package_changed_after_the_build, a_path_in_the_checksum_list, an_empty_checksum_list,
                      a_file_in_the_list_that_nobody_built, no_rpm_to_say_which_version, no_signer_in_that_commit):
            with self.subTest(wrong.__name__):
                self.setUp()
                signer, original, auto = self.own_signer()
                self.newer_signer(original)
                wrong()
                self.assertEqual(auto().returncode, 0)                         # the run goes on as usual
                self.assertEqual(signer.read_text(), original)
                self.assertEqual(_read(self.conf / "signer-release"), "v0.2.0\n")
                self.assertFalse((self.fake / "newer-ran").exists())
                self.assertIn("v0.3.0: ", _read(self.conf / "self-update.log"))
                self.assertEqual([p.name for p in signer.parent.iterdir()], ["elite-sign"])
                self.assertEqual(sorted(p.name for p in self.tmp.glob("elite-sign.*")), [])
                # Told once, with the reason.
                self.assertEqual(len(self.notes()), 1)
                self.assertTrue(self.notes()[0].startswith("Elite: the signer could not update itself | "))
                self.assertTrue(self.notes()[0].endswith(" keeps working, and it tries again every hour."))
                # Not again for an hour, then again.
                (self.fake / "gh.log").unlink()
                self.assertEqual(auto().returncode, 0)
                self.assertFalse(any("compare/main" in c for c in self.calls()))
                old = time.time() - 3700
                os.utime(self.conf / "signer-tried", (old, old))
                self.assertEqual(auto().returncode, 0)
                self.assertTrue(any("compare/main" in c for c in self.calls()))
                self.assertEqual(signer.read_text(), original)
                self.assertEqual(len(self.notes()), 1)

    def test_no_signer_that_is_not_whole_or_does_not_work_here(self):
        signer, original, auto = self.own_signer()
        cases = {
            "not a signer": "echo hi\n",
            "another repository's": original.replace("REPO=djshiye/Elite", "REPO=someone/else"),
            "broken": original.replace("cmd_auto() {", "cmd_auto() {{", 1),
            "needs a tool this PC lacks": original.replace('AUTO_NEEDS="gpg ', 'AUTO_NEEDS="no-such-tool gpg ', 1),
            "stops as it starts": original.replace("set -euo pipefail\n", "set -euo pipefail\nexit 7\n", 1),
            "from before the self-check": original.replace('    self-check) shift; cmd_self_check "$@" ;;\n', "", 1),
            # A copy that could not do this update itself would never get the next one either.
            "can not check a release": original.replace('        if ! attested "$d/$n" "$tag"; then\n',
                                                         '        if ! false; then\n', 1),
            "can not find its own file": original.replace("SELF_PATH=packaging/elite-sign",
                                                           "SELF_PATH=packaging/moved", 1),
        }
        for what, text in cases.items():
            with self.subTest(what):
                self.assertNotEqual(text, original)
                for f in ("signer-tried", "signer-refused", "self-update.log"):
                    (self.conf / f).unlink(missing_ok=True)
                (self.fake / "notify.log").unlink(missing_ok=True)
                (self.fake / f"signer-at-{SHA}").write_text(text)
                self.assertEqual(auto().returncode, 0)
                self.assertEqual(signer.read_text(), original)
                self.assertEqual(_read(self.conf / "signer-release"), "v0.2.0\n")
                self.assertIn("v0.3.0: ", _read(self.conf / "self-update.log"))
                self.assertEqual([p.name for p in signer.parent.iterdir()], ["elite-sign"])
                self.assertEqual(len(self.notes()), 1)
                self.assertTrue(self.notes()[0].startswith("Elite: the signer could not update itself | "),
                                self.notes())
                if what in ("can not check a release", "can not find its own file", "stops as it starts"):
                    self.assertIn("the signer that came with v0.3.0 does not work on this PC: ", self.notes()[0])

    def test_a_signer_nobody_may_change_is_left_alone(self):
        signer, original, auto = self.own_signer()
        self.newer_signer(original)
        signer.chmod(0o555)
        self.addCleanup(signer.chmod, 0o755)
        if os.access(signer, os.W_OK):
            self.skipTest("root can write anywhere")
        self.assertEqual(auto().returncode, 0)
        self.assertEqual(signer.read_text(), original)
        self.assertEqual(self.signer_calls(), [])

    def test_a_draft_is_signed_by_the_signer_it_brings(self):
        # One release can change what is built and the signer together: the new copy is taken
        # first, and it is the one that signs the release.
        signer, original, auto = self.own_signer()
        self.a_draft()
        newer = original.replace('    if "$(readlink -f "$0")" "$tag" > "$CONF/auto.log" 2>&1; then\n',
                                 '    echo signing >> "$FAKE/newer-ran"\n'
                                 '    if "$(readlink -f "$0")" "$tag" > "$CONF/auto.log" 2>&1; then\n', 1)
        self.assertNotEqual(newer, original)
        (self.fake / f"signer-at-{SHA}").write_text(newer)
        self.assertEqual(auto().returncode, 0, _read(self.conf / "auto.log"))
        self.assertEqual(signer.read_text(), newer)
        self.assertEqual(_read(self.fake / "newer-ran"), "signing\n")
        self.assertEqual(_read(self.fake / "drafts"), "")                         # signed and published
        self.assertTrue(self.notes()[-1].startswith("Elite 0.3.0 is signed"))

    def test_a_signer_on_trial_can_sign_nothing(self):
        # A new copy is tried out before it is taken. Even one that skips the update in its trial
        # run and goes straight on to sign the waiting release gets nowhere. Its trial copy is not
        # a program it can start; and if it starts it some other way: while it is on trial gpg
        # only lists keys for it, rpmsign answers no, and its notifications go nowhere.
        ends = '    [ -z "${SIGN_TRIAL:-}" ] || die "${why:-it took no signer from $tag.}"\n'
        sign = '    if "$(readlink -f "$0")" "$tag" > "$CONF/auto.log" 2>&1; then\n'
        for how in ("as it is", "started through bash"):
            with self.subTest(how):
                self.setUp()
                signer, original, auto = self.own_signer()
                self.a_draft()
                eager = original.replace(self.AFTER_UPDATE, "", 1).replace(ends, "", 1)
                self.assertEqual(len(original) - len(eager), len(self.AFTER_UPDATE) + len(ends))
                if how == "started through bash":
                    eager = eager.replace(sign, sign.replace('if "$(', 'if bash "$('), 1)
                    self.assertIn('    if bash "$(readlink -f "$0")" "$tag" >', eager)
                (self.fake / f"signer-at-{SHA}").write_text(eager)
                self.assertEqual(auto().returncode, 1)
                self.assertEqual(signer.read_text(), original)
                self.assertEqual(_read(self.fake / "drafts"), "v0.3.0")           # still a draft
                calls = self.calls()
                # Through bash it did get as far as signing asks its first question.
                self.assertEqual(any("attestation verify --help" in c for c in calls), how == "started through bash")
                self.assertEqual([c for c in calls if c.startswith(("release upload", "release edit", "workflow run"))],
                                 [])
                self.assertEqual(len(self.notes()), 1, self.notes())              # from the signer that is here
                self.assertTrue(self.notes()[0].startswith("Elite 0.3.0 was NOT signed | the signer that came with "
                                                           "v0.3.0 does not work on this PC: "), self.notes())

    def test_the_signer_passes_the_test_it_shares_with_the_module_signers(self):
        # packaging/sign-update-test.py is the same file in all seven repositories. It tests the
        # signer beside it: what a release must pass before its signer is taken, the signers that
        # must not be taken, the hand-over from the signers that came from main, and more.
        r = subprocess.run([PY, "-I", str(PKG / "sign-update-test.py")], capture_output=True, text=True,
                           timeout=900, check=False)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])

    def test_a_draft_waits_while_its_signer_is_not_settled(self):
        # Never signed by an older signer than its own: if the new one can't be had right now, the
        # release waits, says why, and is signed once that is settled.
        signer, original, auto = self.own_signer()
        self.a_draft()
        self.assertEqual(auto().returncode, 1)                  # GitHub does not hand out the signer of that commit
        self.assertFalse((self.fake / "rpmsign.log").exists())
        self.assertEqual(_read(self.fake / "drafts"), "v0.3.0")
        self.assertEqual(self.notes(), ["Elite 0.3.0 could not be signed yet | could not download "
                                        "packaging/elite-sign of v0.3.0. Trying again in an hour."])
        self.assertEqual(auto().returncode, 0)                  # quiet within the hour
        self.assertEqual(len(self.notes()), 1)
        newer = self.newer_signer(original)
        old = time.time() - 3700
        for f in ("signer-tried", "auto-failed-v0.3.0"):
            os.utime(self.conf / f, (old, old))
        self.assertEqual(auto().returncode, 0, _read(self.conf / "auto.log"))
        self.assertEqual(signer.read_text(), newer)
        self.assertEqual(_read(self.fake / "drafts"), "")
        self.assertTrue(self.notes()[-1].startswith("Elite 0.3.0 is signed"))

    def test_a_draft_with_a_file_nobody_built_is_not_signed(self):
        signer, original, auto = self.own_signer()
        self.a_draft()
        self.newer_signer(original)
        (self.fake / "releases/v0.3.0/notes.txt").write_text("hello")
        with (self.fake / "releases/v0.3.0/SHA256SUMS").open("a") as f:
            f.write(f"{hashlib.sha256(b'hello').hexdigest()}  notes.txt\n")
        self.assertEqual(auto().returncode, 1)
        self.assertFalse((self.fake / "rpmsign.log").exists())
        self.assertEqual(signer.read_text(), original)
        self.assertEqual(len(self.notes()), 1)
        self.assertTrue(self.notes()[0].startswith("Elite 0.3.0 was NOT signed | notes.txt of v0.3.0 has no build "
                                                   "provenance"))

    # What the signers on PCs today (2026-12-21 to 23) do before each timer run, word for word.
    BEFORE = r"""#!/bin/bash
set -euo pipefail
REPO=djshiye/Elite
notify() { notify-send -a "Elite" "$1" "${2:-}"; }
SELF_PATH=packaging/elite-sign
self_update() {
    [ -z "${SIGN_SELF_UPDATED:-}" ] || return 0
    local self new
    self="$(readlink -f "$0")"
    [ -w "$self" ] && [ -w "$(dirname "$self")" ] || return 0
    new="$(mktemp "$self.new.XXXXXX")" || return 0
    if ! @FETCH@ > "$new" 2>/dev/null \
       || cmp -s "$new" "$self" \
       || [ "$(head -n1 "$new")" != '#!/bin/bash' ] \
       || ! grep -q "^REPO=$REPO\b" "$new" \
       || ! grep -q '^cmd_auto()' "$new" \
       || ! bash -n "$new" 2>/dev/null; then
        rm -f "$new"
        return 0
    fi
    chmod 755 "$new" && mv -f "$new" "$self" || { rm -f "$new"; return 0; }
    notify "Elite: the signer updated itself" "It now runs the newest version from main."
    SIGN_SELF_UPDATED=1 exec "$self" auto
}
self_update
echo "the old signer went on" >> "$FAKE/old-ran"
""".replace("@FETCH@", "gh api -H 'Accept: application/vnd.github.raw' "
                       '"repos/$REPO/contents/$SELF_PATH?ref=main"')

    def test_signers_already_on_a_pc_take_this_one_from_main_one_last_time(self):
        signer, _, auto = self.own_signer(came_with=None)
        signer.write_text(self.BEFORE)
        new = SIGN.read_text()
        (self.fake / "signer-at-main").write_text(new)
        (self.fake / f"signer-at-{SHA}").write_text(self.BEFORE)         # the newest release holds the old one
        for _ in range(3):
            self.assertEqual(auto().returncode, 0)
            self.assertEqual(signer.read_text(), new)
        self.assertFalse((self.fake / "old-ran").exists())
        self.assertEqual(_read(self.conf / "signer-release"), "v0.3.0\n")
        # It asked main once, as the old signer, and never again; the old signer in the release stays there.
        self.assertEqual([c.split("?ref=")[1] for c in self.signer_calls()], ["main"])
        self.assertEqual(self.notes(),
                         ["Elite: the signer updated itself | It now runs the newest version from main."])
        self.assertNotIn("$SELF_PATH?ref=main", new)

    # What every system has, whatever else is installed: the shell and its base tools.
    BASE_TOOLS = ("bash sh cat chmod cp cut date dirname basename head install ln ls mkdir mktemp mv readlink rm "
                  "sleep sort stat tail touch tr uniq wc env grep sed awk id true false").split()

    def test_a_run_uses_no_tool_it_does_not_ask_for(self):
        """A tool the signer uses without asking for it (AUTO_NEEDS) is one a PC may lack: the new copy would
        pass its own check there and fail at work. So here it finds the shell, the base tools and what it asks
        for, and nothing else."""
        signer, original, auto = self.own_signer()
        newer = self.newer_signer(original)
        needs = re.search(r'(?m)^AUTO_NEEDS="(.+)"$', original).group(1).split()
        only = self.tmp / "only"
        only.mkdir()
        ours = self.env["PATH"].split(":")[0]               # the stand-ins of these tests, then the system's own
        for name in {*self.BASE_TOOLS, *needs, *FAKES}:
            real = shutil.which(name, path=f"{ours}:/usr/bin:/bin:/usr/sbin:/sbin") or shutil.which(name)
            if real:
                (only / name).symlink_to(real)
            elif name in needs:
                (only / name).write_text("#!/bin/sh\nexit 0\n")
                (only / name).chmod(0o755)
        r = auto(PATH=str(only))
        said = r.stderr + _read(self.conf / "self-update.log")
        self.assertEqual((r.returncode, signer.read_text() == newer), (0, True), said)
        self.assertNotIn("not found", said)
        self.a_draft()                                       # and the same for a run that has a release to sign
        (self.fake / "attested").write_text("")
        r = auto(PATH=str(only))
        self.assertNotIn("not found", r.stderr + _read(self.conf / "self-update.log"))

    def test_self_check_says_ready_only_with_the_tools_and_the_key(self):
        r = self.run_sign("self-check")
        self.assertEqual((r.returncode, r.stdout), (0, "signer ready\n"))
        (self.conf / "key-fingerprint").write_text("0" * 40 + "\n")
        self.assertNotEqual(self.run_sign("self-check").returncode, 0)

    def test_self_check_of_a_release_needs_this_very_signer_in_it(self):
        (self.fake / f"signer-at-{SHA}").write_text(SIGN.read_text())
        r = self.run_sign("self-check", "v0.3.0")
        self.assertEqual((r.returncode, r.stdout), (0, "signer ready\n"), r.stderr)
        (self.fake / f"signer-at-{SHA}").write_text(SIGN.read_text() + "# another\n")
        r = self.run_sign("self-check", "v0.3.0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("the signer of v0.3.0 is not this one", r.stderr)
        self.assertEqual(sorted(p.name for p in self.tmp.glob("elite-sign.*")), [])

    def test_auto_says_not_signed_and_why(self):
        (self.fake / "attested").write_text("")
        self.assertEqual(self.run_sign("auto").returncode, 1)
        note = _read(self.fake / "notify.log")
        self.assertIn("Elite 0.3.0 was NOT signed", note)
        self.assertIn("build provenance", note)
        self.assertTrue((self.conf / "auto-failed-v0.3.0").exists())

    def test_auto_retries_a_failed_publish_a_few_times_then_stops(self):
        (self.fake / "releases/v0.3.0/elite-repo.tar.gz").write_bytes(b"x")
        (self.fake / "site_version").write_text("0.2.0-1\n")
        (self.fake / "runs").write_text("completed\n")
        marker = self.conf / "publishing-v0.3.0"
        for n in (1, 2, 3):
            self.assertEqual(self.run_sign("auto").returncode, 0)
            self.assertEqual(len(_read(self.fake / "workflow_runs").splitlines()), n)
            old = time.time() - 1300
            os.utime(marker, (old, old))
        self.assertEqual(self.run_sign("auto").returncode, 1)
        self.assertIn("signed but NOT published", _read(self.fake / "notify.log").splitlines()[-1])


# ---- the files and workflows around it ----------------------------------------------------

class PublishingFiles(unittest.TestCase):
    def test_the_key_is_dinos(self):
        if not shutil.which("gpg"):
            self.skipTest("needs gpg")
        with tempfile.TemporaryDirectory() as home:
            out = subprocess.run(["gpg", "--batch", "--with-colons", "--import-options", "show-only", "--import",
                                  str(PKG / "RPM-GPG-KEY-elite")], env=dict(os.environ, GNUPGHOME=home),
                                 capture_output=True, text=True, check=True).stdout
        pubs = [ln for ln in out.splitlines() if ln.startswith("pub:")]
        self.assertEqual(len(pubs), 1)
        self.assertIn(f"fpr:::::::::{FPR}:", out)

    def test_the_fingerprint_is_the_same_everywhere(self):
        spaced = " ".join(FPR[i:i + 4] for i in range(0, 40, 4))
        self.assertIn(f'FPR="{FPR}"', (ROOT / "install.sh").read_text())
        self.assertEqual((ROOT / "docs/INSTALL.md").read_text().count(f"= {FPR} ]"), 3)
        self.assertIn(spaced, (ROOT / "docs/SIGNING.md").read_text())
        self.assertIn(spaced, (PKG / "site/index.html").read_text())

    def test_packages_carry_the_repository_and_key(self):
        repo = (PKG / "elite.repo").read_text()
        for line in ("baseurl=https://djshiye.github.io/Elite/rpms/", "includepkgs=elite elite-*", "gpgcheck=1",
                     "repo_gpgcheck=1", "gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite"):
            self.assertIn(line + "\n", repo)
        spec = (PKG / "elite.spec").read_text()
        self.assertIn("packaging/elite.repo %{buildroot}%{_sysconfdir}/yum.repos.d/elite.repo", spec)
        self.assertIn("packaging/RPM-GPG-KEY-elite %{buildroot}%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-elite", spec)
        sources = (PKG / "deb/elite.sources").read_text()
        self.assertIn("URIs: https://djshiye.github.io/Elite/apt/\n", sources)
        self.assertIn("Signed-By: /usr/share/keyrings/elite.asc\n", sources)
        deb = (PKG / "deb/build-deb.sh").read_text()
        self.assertIn('packaging/RPM-GPG-KEY-elite "$root/usr/share/keyrings/elite.asc"', deb)
        self.assertIn("-Zxz", deb)  # the signer reads the control file with Python alone
        pref = (PKG / "deb/elite.pref").read_text()
        self.assertIn("Package: *\nPin: release o=Elite\nPin-Priority: -1\n", pref)
        self.assertIn("Package: elite elite-*\nPin: release o=Elite\nPin-Priority: 500\n", pref)

    def test_arch_packages_are_xz_for_the_signer(self):
        self.assertIn("PKGEXT=.pkg.tar.xz", (PKG / "arch/build-pkg.sh").read_text())
        wf = ROOT / ".github/workflows"
        for f in (PKG / "arch/build-pkg.sh", wf / "packages.yml", wf / "release.yml"):
            self.assertNotIn(".pkg.tar.zst", f.read_text(), f.name)

    def test_workflows_pin_every_action(self):
        for f in (ROOT / ".github/workflows").glob("*.yml"):
            for line in f.read_text().splitlines():
                m = re.match(r"\s*(?:-\s*)?uses:\s*(\S+)", line)
                if m and not m.group(1).startswith("./"):
                    self.assertRegex(m.group(1), r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$", f"{f.name}: {line}")

    def test_release_is_a_draft_with_provenance_and_the_names_the_signer_wants(self):
        rel = (ROOT / ".github/workflows/release.yml").read_text()
        job = rel[rel.index("\n  release:\n"):]
        self.assertIn("needs: [gate, checks, packages]", job)
        self.assertIn("      id-token: write", job)
        self.assertIn("      attestations: write", job)
        self.assertNotIn("id-token", rel[:rel.index("\n  release:\n")])
        self.assertLess(job.index("- name: Fixed names and checksums"), job.index("- name: Build provenance"))
        self.assertLess(job.index("- name: Build provenance"), job.index("- name: Draft release"))
        self.assertIn("--draft", job)
        self.assertIn("--verify-tag", job)
        self.assertIn('git merge-base --is-ancestor "$GITHUB_SHA" origin/main', rel)
        sign = SIGN.read_text()
        for name in ASSETS:
            self.assertIn(f"out/{name}", job)
            self.assertIn(name, sign)
        # SHA256SUMS goes up last: the signer starts when it sees it.
        self.assertGreater(job.index('gh release upload "$tag" out/SHA256SUMS'), job.index('gh release create "$tag"'))

    def test_what_gets_signed_is_built_apart_from_everything_that_is_installed_and_run(self):
        # The jobs that install and run other people's programs (the modules, four extensions from
        # extensions.gnome.org) are not the jobs that build. A build job runs the system's build
        # tools and this repository, takes the package's checksum and uploads it, and that is all.
        text = (ROOT / ".github/workflows/packages.yml").read_text()
        jobs = {j.split(":\n", 1)[0]: j for j in re.split(r"(?m)^  (?=[a-z-]+:\n)", text.split("\njobs:\n", 1)[1])}
        for name, key, files in (("fedora", "fedora", "out/*.rpm"), ("ubuntu", "${{ matrix.artifact }}", "out/*.deb"),
                                 ("arch", "arch", "out/*.pkg.tar.xz")):
            with self.subTest(name):
                job = jobs[name]
                steps = re.findall(r"(?m)^      - (?:name|uses): (.+)$", job)
                self.assertEqual([st.split("@")[0] for st in steps], ["Build tools", "actions/checkout", "Build",
                                                                      "Seal the package", "actions/upload-artifact"])
                self.assertNotIn("continue-on-error", job)
                self.assertNotIn("install_test", job)
                self.assertEqual(job.count(f"          path: {files}\n"), 1)
                self.assertIn(f'echo "{key}=$(sha256sum "$1" | cut -d\' \' -f1)" >> "$GITHUB_OUTPUT"', job)
                out = "ubuntu-gnome51" if name == "ubuntu" else name
                self.assertIn(f"      {out}: ${{{{ steps.seal.outputs.{out} }}}}\n", job)
                self.assertIn(f"      {out}:\n        value: ${{{{ jobs.{name}.outputs.{out} }}}}\n", text)
                # The other job takes the uploaded file; it builds nothing and uploads no package.
                tested = jobs[f"{name}-installed"]
                self.assertIn(f"    needs: {name}\n    if: inputs.install_test\n", tested)
                self.assertIn("actions/download-artifact@", tested)
                self.assertNotIn("      - name: Build\n", tested)
                self.assertNotIn(f"          path: {files}\n", tested)
                self.assertIn("tests/smoke/app-gnome/run.sh", tested)
        self.assertIn("    needs: [fedora-installed, ubuntu-installed, arch-installed]\n", jobs["upgrade-login"])
        # Release compares each file with its build job's checksum, and attests right after.
        release = (ROOT / ".github/workflows/release.yml").read_text()
        job = release[release.index("\n  release:\n"):]
        self.assertNotIn("continue-on-error", job)
        steps = re.findall(r"(?m)^      - (?:name|uses): (.+)$", job)
        self.assertEqual([st.split("@")[0] for st in steps], ["actions/download-artifact", "Fixed names and checksums",
                                                              "Build provenance", "Draft release"])
        for env, out, file in (("BUILT_FEDORA", "fedora", "elite.x86_64.rpm"),
                               ("BUILT_UBUNTU_GNOME51", "ubuntu-gnome51", "elite-gnome51.deb"),
                               ("BUILT_ARCH", "arch", "elite.pkg.tar.xz")):
            self.assertIn(f"          {env}: ${{{{ needs.packages.outputs.{out} }}}}\n", job)
            self.assertIn(f'          as_built out/{file} "${env}"\n', job)
        # After the last comparison nothing touches the files before they are attested.
        last = 'as_built out/elite.pkg.tar.xz "$BUILT_ARCH"\n'
        rest = job[job.index(last):job.index("      - name: Build provenance\n")]
        self.assertEqual(rest.splitlines()[1:], [
            "          (cd out && sha256sum -- elite.x86_64.rpm elite-gnome51.deb elite.pkg.tar.xz > SHA256SUMS)",
            "          cat out/SHA256SUMS"])
        # Exactly the files in the checksum list are attested: the signer checks every file in the list.
        attested = re.findall(r"(?m)^            out/(\S+)$",
                              job[job.index("subject-path: |"):job.index("      - name: Draft release")])
        self.assertEqual(sorted(attested), sorted(ASSETS))
        self.assertIn("sha256sum -- " + " ".join(ASSETS) + " > SHA256SUMS", job)
        # The comparison itself, as the workflow runs it.
        body = release[release.index("          as_built() {"):release.index("          mkdir out\n")]
        script = "set -eu\n" + "\n".join(ln[10:] for ln in body.splitlines()) + '\nas_built "$1" "$2"\n'
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "elite.x86_64.rpm"
            f.write_bytes(b"package")
            good = hashlib.sha256(b"package").hexdigest()
            for given, ok in ((good, True), ("0" * 64, False), ("", False), (good[:63], False),
                              (good.upper(), False), (good + " x", False)):
                r = subprocess.run(["sh", "-c", script, "sh", str(f), given], capture_output=True, text=True,
                                   check=False)
                self.assertEqual(r.returncode == 0, ok, (given, r.stdout))

    def test_signer_checks_provenance_before_signing(self):
        sign = SIGN.read_text()
        body = sign[sign.index("cmd_publish() {"):sign.index("\nnotify() {")]
        order = [body.index('check_on_main "$tag"'), body.index("gh release download"),
                 body.index('attested "$f"'), body.index("rpmsign --define")]
        self.assertEqual(order, sorted(order))
        self.assertIn('--cert-identity "https://github.com/$REPO/.github/workflows/release.yml@$ref"', sign)
        self.assertIn('--source-digest "$sha"', sign)
        self.assertIn("--deny-self-hosted-runners", sign)
        self.assertIn("REPO=djshiye/Elite\n", sign)

    def test_repo_workflow_checks_before_it_publishes(self):
        wf = (ROOT / ".github/workflows/repo.yml").read_text()
        self.assertIn("workflow_dispatch:", wf)
        self.assertNotIn("\n  push:", wf)
        self.assertIn("permissions: {}", wf)
        pub = wf[wf.index("\n  publish:\n"):wf.index("\n  deploy:\n")]
        self.assertIn("needs: [apt, pacman]", pub)
        self.assertNotIn("pages: write", pub)
        for check in ("refusing: links or devices", "refusing: unexpected paths", "rpmkeys --root",
                      "for d in site/apt site/apt/gnome51; do", "gpgv --keyring ./key.gpg \"$d/InRelease\"",
                      "refusing: $EVR is older"):
            self.assertIn(check, pub)
        # The frozen folder for GNOME 50 may be missing only as a whole (after a change of key): a
        # folder with anything of its own in it is checked like the other.
        for only_as_a_whole in ('[ "$(ls -A site/apt)" = gnome51 ]', '[ "$(ls -A /srv/site/apt)" = gnome51 ]'):
            self.assertEqual(wf.count(only_as_a_whole), 1)
        self.assertLess(pub.index("Never go back"), pub.index("upload-pages-artifact"))
        for job in ("apt", "pacman", "publish", "deploy"):
            part = wf[wf.index(f"\n  {job}:\n"):]
            self.assertIn("if: github.repository == 'djshiye/Elite' && github.ref == 'refs/heads/main'",
                          part[:part.index("steps:")])
        # The signer and the workflow agree on what a bundle may hold.
        sign = SIGN.read_text()
        allow = re.search(r"grep -Evx '([^']+)'", sign).group(1)
        self.assertIn(allow, wf)


class TagCommit(unittest.TestCase):
    """elite-sign finds the commit of a release tag in this SHA-256 repository (v0.1.0 was refused)."""

    def run_tag_commit(self, answers: dict[str, str]) -> subprocess.CompletedProcess:
        src = SIGN.read_text()
        start = src.index("tag_commit() {")
        func = src[start:src.index("\n}\n", start) + 3]
        with tempfile.TemporaryDirectory() as tmp:
            gh = Path(tmp, "gh")
            cases = "".join(f'    *"{k}"*) echo "{v}" ;;\n' for k, v in answers.items())
            gh.write_text('#!/bin/bash\ncase "$*" in\n' + cases + '    *) exit 1 ;;\nesac\n')
            gh.chmod(0o755)
            env = {"PATH": f"{tmp}:/usr/bin:/bin", "REPO": "djshiye/Elite"}
            return subprocess.run(["bash", "-c", func + '\ntag_commit "$1"', "x", "v0.1.0"],
                                  env=env, capture_output=True, text=True, timeout=30, check=False)

    def test_sha256_commit(self):
        sha = "f240b651d07a82e833baa164c7c4b886e82def9f5c8a047be1f00a14a5798e4d"
        r = self.run_tag_commit({"git/ref/tags/v0.1.0": f"commit {sha}"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, sha))

    def test_sha256_annotated_tag(self):
        tag, sha = "a" * 64, "b" * 64
        r = self.run_tag_commit({"git/ref/tags/v0.1.0": f"tag {tag}", f"git/tags/{tag}": f"commit {sha}"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, sha))

    def test_sha1_commit(self):
        sha = "c" * 40
        r = self.run_tag_commit({"git/ref/tags/v0.1.0": f"commit {sha}"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, sha))

    def test_bad_id_refused(self):
        r = self.run_tag_commit({"git/ref/tags/v0.1.0": "commit " + "d" * 50})
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
