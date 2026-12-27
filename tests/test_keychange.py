"""A change of the signing key: the parts of install.sh for it that run anywhere.

    python3 -I -m unittest discover -s tests -v

tests/smoke/keychange/run.sh rehearses the whole change with the real package managers
(.github/workflows/key-change.yml). docs/SIGNING.md, "Stolen or lost key", is the plan.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = (ROOT / "install.sh").read_text()
REHEARSAL = (ROOT / "tests/smoke/keychange/run.sh").read_text()
GUIDE = (ROOT / "docs/SIGNING.md").read_text()
MODULES = "fedora-glass trayicons soundmix clipperino spawn wheelguard everbar".split()
PACKAGES = [*MODULES, "everglass"]        # the name fedora-glass has from 2.0.0 on
# Where each package puts its copy of the key on Fedora (Clipperino's has another name).
RPM_KEYS = ["elite", "fedora-glass", "spawn", "trayicons", "djshiye-clipperino", "wheelguard", "soundmix", "everbar"]


def function(name: str) -> str:
    """One function of install.sh, as text."""
    m = re.search(rf"^{name}\(\) \{{.*?^\}}\n", INSTALL, re.S | re.M)
    assert m, f"install.sh has no {name}()"
    return m.group(0)


def one_line(name: str) -> str:
    """A function of install.sh that is written on one line."""
    m = re.search(rf"^{name}\(\) +\{{ .* \}}\n", INSTALL, re.M)
    assert m, f"install.sh has no one-line {name}()"
    return m.group(0)


class TheThreeLines(unittest.TestCase):
    def test_the_trusted_key_the_retired_ones_and_the_last_versions_are_one_line_each(self):
        # The rehearsal swaps exactly these three lines, and so does the plan in the guide.
        fpr = re.findall(r'^FPR="([0-9A-F]{40})"$', INSTALL, re.M)
        retired = re.findall(r'^RETIRED="([0-9A-F ]*)"$', INSTALL, re.M)
        last = re.findall(r'^LAST="([a-z0-9.= -]*)"$', INSTALL, re.M)
        self.assertEqual(len(fpr), 1)
        self.assertEqual(len(retired), 1)
        self.assertEqual(len(last), 1)
        self.assertEqual(len(re.findall(r"^(FPR|RETIRED|LAST)=", INSTALL, re.M)), 3)
        self.assertIn('-e "s/^LAST=.*/LAST=', REHEARSAL)
        self.assertIn("`LAST`", GUIDE)
        # No retired key, no last versions. With one: a version for each of the seven, and for nothing
        # else. (One that is missing would let that package's strange versions pass.)
        entries = dict(e.split("=", 1) for e in last[0].split())
        self.assertEqual(len(entries), len(last[0].split()), "a package is named twice")
        self.assertEqual(sorted(entries), sorted(["elite", *MODULES]) if retired[0].split() else [])
        for version in entries.values():
            self.assertRegex(version, r"^\d+(\.\d+)+$")
        for old in retired[0].split():
            self.assertRegex(old, r"^[0-9A-F]{40}$")
            self.assertNotEqual(old, fpr[0], "the key in use can't be a retired one")
        self.assertEqual(len(set(retired[0].split())), len(retired[0].split()))

    def test_the_key_in_the_script_is_the_key_in_the_package(self):
        if not shutil.which("gpg"):
            self.skipTest("no gpg")
        with tempfile.TemporaryDirectory() as home:
            out = subprocess.run(["gpg", "--homedir", home, "--batch", "--with-colons", "--import-options", "show-only",
                                  "--import", str(ROOT / "packaging/RPM-GPG-KEY-elite")],
                                 capture_output=True, text=True, check=True).stdout
        self.assertIn(re.search(r'^FPR="(.*)"$', INSTALL, re.M).group(1), out)


class EveryCopyOfTheKey(unittest.TestCase):
    def test_fedora_every_packages_key_file_is_renewed(self):
        line = re.search(r"renew_key_files /etc/pki/rpm-gpg RPM-GPG-KEY- \"\" (.*)", INSTALL).group(1)
        self.assertEqual(sorted(line.split()), sorted(RPM_KEYS))

    def test_ubuntu_every_packages_key_file_is_renewed(self):
        self.assertIn('renew_key_files /usr/share/keyrings "" .asc elite $MODULES', INSTALL)
        self.assertEqual(re.search(r'^MODULES="(.*)"$', INSTALL, re.M).group(1).split(), MODULES)

    def test_the_rehearsal_builds_its_packages_with_those_names(self):
        self.assertEqual(re.search(r'^MODULES="(.*)"$', REHEARSAL, re.M).group(1).split(), MODULES)
        self.assertIn('rpm_key() { case "$1" in clipperino) echo djshiye-clipperino ;; *) echo "$1" ;; esac; }',
                      REHEARSAL)

    def test_the_guide_names_every_place(self):
        for name in RPM_KEYS:
            self.assertIn(f"RPM-GPG-KEY-{name}", GUIDE)
        for where in ("/usr/share/keyrings/", "/var/cache/libdnf5", "/var/cache/PackageKit/", "rpmkeys --delete",
                      "pacman-key --delete", "/var/lib/apt/lists/", "/var/lib/pacman/sync/", "/var/lib/elite/arch"):
            self.assertIn(where, GUIDE)

    def test_removing_elite_forgets_the_retired_keys_too(self):
        self.assertIn('for k in $FPR $RETIRED; do sudo rpmkeys --delete "$k"', INSTALL)
        self.assertIn("forget_dnf_lists $FPR $RETIRED", INSTALL)
        self.assertIn('for k in $FPR $RETIRED; do sudo pacman-key --delete "$k"', INSTALL)
        # ...and what it calls is there by then: the script runs from the top down.
        self.assertLess(INSTALL.index("forget_dnf_lists() {"), INSTALL.index('if [ "${1:-}" = --remove ]; then'))


class NothingOnTrust(unittest.TestCase):
    """A step that is refused must stop the move, and never pass for done."""

    OLD = "A" * 24 + "0123456789ABCDEF"

    def gone(self, family: str, tools: str) -> subprocess.CompletedProcess:
        """Runs retired_gone for one retired key, with stand-ins for the system's tools."""
        with tempfile.TemporaryDirectory() as d:
            script = (f'set -eu\nfamily={family}\nRETIRED={self.OLD}\nMODULES=""\nHOME={d}\n'
                      + one_line("fail") + one_line("key_id") + one_line("dnf_cache_of_yours") + tools
                      + function("retired_gone") + "retired_gone\necho gone\n")
            return subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=False,
                                  env={"PATH": os.environ["PATH"]})

    def test_fedora_all_clear(self):
        done = self.gone("fedora", 'rpmkeys() { echo "ffff0000 somebody else"; }\nsudo() { echo looked; }\n')
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "gone"), done.stderr)

    def test_fedora_rpm_still_has_the_key(self):
        done = self.gone("fedora", f'rpmkeys() {{ echo "{self.OLD.lower()} Elite public key"; }}\n'
                                   "sudo() { echo looked; }\n")
        self.assertEqual(done.returncode, 1)
        self.assertIn("still trusts", done.stderr)
        self.assertIn("rpm's list of keys", done.stderr)

    def test_fedora_a_copy_is_left_in_a_cache_folder(self):
        left = "/var/cache/PackageKit/45/metadata/spawn-00/pubring/0123456789ABCDEF.pub"
        done = self.gone("fedora", f'rpmkeys() {{ :; }}\nsudo() {{ echo {left}; echo looked; }}\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn(left, done.stderr)

    def test_fedora_a_look_that_is_refused_is_not_a_clean_look(self):
        for tools in ('rpmkeys() { return 1; }\nsudo() { echo looked; }\n',
                      'rpmkeys() { :; }\nsudo() { return 1; }\n',
                      'rpmkeys() { :; }\nsudo() { :; }\n'):       # it said nothing at all
            done = self.gone("fedora", tools)
            self.assertEqual(done.returncode, 1, tools)
            self.assertNotIn("gone", done.stdout)

    def test_arch(self):
        clean = self.gone("arch", 'sudo() { echo "pub rsa4096"; echo "      FFFF0000"; }\n')
        self.assertEqual((clean.returncode, clean.stdout.strip()), (0, "gone"), clean.stderr)
        still = self.gone("arch", f'sudo() {{ echo "pub rsa4096"; echo "      {self.OLD}"; }}\n')
        self.assertEqual(still.returncode, 1)
        self.assertIn("pacman's list of keys", still.stderr)
        refused = self.gone("arch", "sudo() { return 1; }\n")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("could not be read", refused.stderr)

    def test_the_password_comes_first_and_no_refusal_is_swallowed(self):
        body = function("install_elite")
        self.assertLess(body.index("sudo true || fail"), body.index("look_before"))
        self.assertLess(body.index("look_before"), body.index("renew_key_files"))
        changes = ("sudo install", "sudo rm", "sudo sh", "sudo rpmkeys", "sudo pacman-key --delete")
        first_change = min(body.index(step) for step in changes)
        self.assertLess(body.index("look_before"), first_change, "what is here is noted before anything changes")
        for line in body.splitlines():
            if "sudo " in line and "#" not in line.split("sudo ")[0]:
                self.assertNotRegex(line, r"\|\| (:|true|continue)\b", line.strip())
        self.assertRegex(INSTALL, r'(?m)^moved=""')
        self.assertNotIn("${moved:-}", INSTALL)

    def test_dnfs_folders_are_emptied_of_exactly_these_repositories(self):
        """forget_dnf_lists, really run on a cache folder of your own (the system's two get the same lines)."""
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d, "libdnf5")
            hex16 = "0123456789abcdef"
            for name in ("elite", "liquid-glass", "elite-setup", "elite-setup-spawn", "fedora", "spawnx", *PACKAGES):
                Path(cache, f"{name}-{hex16}", "pubring").mkdir(parents=True)
                for key in ("0123456789ABCDEF", "FEDCBA9876543210"):
                    Path(cache, f"{name}-{hex16}", "pubring", f"{key}.pub").write_text("key")
            Path(cache, "elite-notes").mkdir()
            script = ('set -eu\nsudo() { :; }\nPACKAGES="' + " ".join(PACKAGES) + '"\n'
                      + one_line("key_id") + one_line("dnf_cache_of_yours") + function("forget_dnf_lists")
                      + f"forget_dnf_lists {self.OLD}\n")
            subprocess.run(["sh", "-c", script], check=True, capture_output=True,
                           env={"PATH": os.environ["PATH"], "XDG_CACHE_HOME": d, "HOME": d})
            left = sorted(str(f.relative_to(cache)) for f in cache.rglob("*") if f.is_file() or not any(f.iterdir()))
        # Somebody else's repositories stay, without the retired key; a folder of another name stays too.
        self.assertEqual(left, ["elite-notes", f"fedora-{hex16}/pubring/FEDCBA9876543210.pub",
                                f"spawnx-{hex16}/pubring/FEDCBA9876543210.pub"])


@unittest.skipUnless(shutil.which("gpg"), "no gpg")
class RenewingKeyFiles(unittest.TestCase):
    """renew_key_files, really run, with two throwaway keys and no root."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        home = cls.dir / "gnupg"
        home.mkdir(mode=0o700)
        cls.fpr = {}
        for k in ("before", "now"):
            subprocess.run(["gpg", "--homedir", str(home), "--batch", "--passphrase", "", "--quick-gen-key",
                            f"{k} <{k}@example.invalid>", "ed25519", "sign", "never"], check=True, capture_output=True)
            (cls.dir / f"{k}.asc").write_bytes(subprocess.run(
                ["gpg", "--homedir", str(home), "--armor", "--export", f"{k}@example.invalid"],
                check=True, capture_output=True).stdout)
            cls.fpr[k] = re.search(r"^fpr:+([0-9A-F]{40}):", subprocess.run(
                ["gpg", "--homedir", str(home), "--with-colons", "--list-keys", f"{k}@example.invalid"],
                check=True, capture_output=True, text=True).stdout, re.M).group(1)
        subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=False, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def renew(self, files: dict[str, str | None], names: str) -> tuple[str, dict[str, bytes | None]]:
        """Runs renew_key_files over a folder of key files (name: which key, None: no file). Returns what it
        says of $moved, and the files afterwards."""
        with tempfile.TemporaryDirectory() as d:
            keys = Path(d, "keys")
            keys.mkdir()
            Path(d, "work").mkdir(mode=0o700)
            for name, which in files.items():
                if which:
                    shutil.copy(self.dir / f"{which}.asc", keys / f"pre-{name}.post")
            script = (f'set -eu\nsudo() {{ "$@"; }}\nwork={d}/work\nkey={self.dir}/now.asc\nFPR={self.fpr["now"]}\n'
                      + function("key_fprs") + function("renew_key_files")
                      + f'renew_key_files {keys} pre- .post {names}\necho "moved=${{moved:-}}"\n')
            out = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=True,
                                 env={"PATH": os.environ["PATH"]}).stdout.strip()
            after = {n: (keys / f"pre-{n}.post").read_bytes() if (keys / f"pre-{n}.post").exists() else None
                     for n in files}
        return out, after

    def test_a_copy_of_the_key_before_is_replaced_and_the_rest_is_left(self):
        now = (self.dir / "now.asc").read_bytes()
        said, after = self.renew({"elite": "before", "spawn": "now", "wheelguard": None, "other": "before"},
                                 "elite spawn wheelguard")
        self.assertEqual(said, "moved=yes")
        self.assertEqual(after["elite"], now)
        self.assertEqual(after["spawn"], now)
        self.assertIsNone(after["wheelguard"], "a package that isn't installed gets no key file")
        self.assertEqual(after["other"], (self.dir / "before.asc").read_bytes(), "only the names it was given")

    def test_nothing_moves_when_every_copy_is_todays_key(self):
        said, after = self.renew({"elite": "now", "spawn": "now", "wheelguard": None}, "elite spawn wheelguard")
        self.assertEqual(said, "moved=")
        self.assertIsNone(after["wheelguard"])

    def by_hand(self, downloaded: bytes) -> str:
        """The guide's first block for a PC with one module, run on this download: what it says, and then
        MADE or NONE for the file that the commands after it install."""
        block = re.search(r"^### A PC with a module, but without Elite\n.*?^```sh\n(.*?)^```\n", GUIDE,
                          re.S | re.M).group(1)
        with tempfile.TemporaryDirectory() as d:
            Path(d, "download").write_bytes(downloaded)
            lines = []
            for line in block.splitlines():
                if line.startswith("old="):
                    line = f"old={self.fpr['before']}"
                elif line.startswith("new="):
                    line = f"new={self.fpr['now']}"
                elif line.startswith("curl "):
                    self.assertIn("https://djshiye.github.io/Elite/RPM-GPG-KEY-elite", line)
                    line = f"cp {d}/download $d/downloaded"
                lines.append(line)
            self.assertEqual(sum(ln.startswith(("old=", "new=", "cp ")) for ln in lines), 3, block)
            script = "\n".join(lines) + "\n[ -f $d/key ] && echo MADE || echo NONE\n"
            return subprocess.run(["sh", "-eu", "-c", script], capture_output=True, text=True, check=True,
                                  env={"PATH": os.environ["PATH"], "HOME": d, "TMPDIR": d}).stdout

    def test_by_hand_only_the_new_key_and_nothing_else_is_taken(self):
        now, before = (self.dir / "now.asc").read_bytes(), (self.dir / "before.asc").read_bytes()
        self.assertEqual(self.by_hand(now).split(), ["MADE"])
        for what, download in (("the key before", before), ("the new key and another", now + before),
                               ("another key and the new one", before + now), ("no key", b"<html>not found</html>\n")):
            said = self.by_hand(download)
            self.assertIn("STOP", said, what)
            self.assertTrue(said.rstrip().endswith("NONE"), what)

    def test_a_file_that_is_no_key_is_replaced_too(self):
        (self.dir / "junk.asc").write_text("not a key\n")
        said, after = self.renew({"elite": "junk"}, "elite")
        self.assertEqual(said, "moved=yes")
        self.assertEqual(after["elite"], (self.dir / "now.asc").read_bytes())


def run_sh(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", "set -eu\n" + script], capture_output=True, text=True, check=False,
                          env={"PATH": os.environ["PATH"]})


class AVersionThatWasNeverElites(unittest.TestCase):
    """What a PC took from whoever else held a retired key, found before anything is changed."""

    OLD = "A" * 24 + "0123456789ABCDEF"
    LAST = ("elite=0.5.0 fedora-glass=1.9.0 trayicons=1.4.1 soundmix=0.1.2 clipperino=2.1.0 spawn=1.8.3 "
            "wheelguard=1.15.1")

    def version_here(self, family: str, tool: str, package: str = "spawn") -> str:
        done = run_sh(f"family={family}\n{tool}\n" + function("version_here") + f"version_here {package}\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_the_version_as_dino_numbers_it_on_each_system(self):
        self.assertEqual(self.version_here("fedora", 'rpm() { echo "(none):1.8.3"; }'), "1.8.3")
        self.assertEqual(self.version_here("fedora", 'rpm() { echo "2:1.0"; }'), "!2:1.0")
        self.assertEqual(self.version_here("fedora", 'rpm() { echo "package spawn is not installed"; return 1; }'), "")
        deb = 'dpkg_query() { case "$*" in *Status*) echo %s ;; *) echo %s ;; esac; }\nalias dpkg-query=dpkg_query'
        # (the real names of today's packages: Elite's is 0.5.0-1+gnome51, a module's 1.8.3-1)
        self.assertEqual(self.version_here("debian", deb % ("installed", "0.5.0-1+gnome51")), "0.5.0")
        self.assertEqual(self.version_here("debian", deb % ("installed", "1.8.3-1")), "1.8.3")
        self.assertEqual(self.version_here("debian", deb % ("installed", "1:0.1-1")), "!1:0.1-1")
        self.assertEqual(self.version_here("debian", deb % ("not-installed", "")), "")
        self.assertEqual(self.version_here("arch", 'pacman() { echo "spawn 1.8.3-1"; }'), "1.8.3")
        self.assertEqual(self.version_here("arch", 'pacman() { echo "spawn 1:1.0-1"; }'), "!1:1.0-1")
        self.assertEqual(self.version_here("arch", 'pacman() { return 1; }'), "")

    @unittest.skipUnless(shutil.which("dpkg"), "no dpkg")
    def test_above_the_last_release_under_the_retired_key(self):
        def above(package: str, version: str) -> bool:
            done = run_sh(f'family=debian\nLAST="{self.LAST}"\n' + function("newer") + one_line("origin_of")
                          + function("above_last") + f"above_last {package} '{version}'\n")
            self.assertIn(done.returncode, (0, 1), done.stderr)
            return done.returncode == 0
        self.assertTrue(above("elite", "0.5.1"))
        self.assertTrue(above("elite", "3.0"))
        self.assertTrue(above("spawn", "1.10.0"), "by number, not by letter")
        self.assertTrue(above("spawn", "1.8.3a"))
        self.assertTrue(above("trayicons", "!1:0.1"), "an epoch makes any number an update")
        self.assertFalse(above("elite", "0.5.0"))
        self.assertFalse(above("elite", "0.4.0"))
        self.assertFalse(above("trayicons", "1.4"))
        self.assertTrue(above("everglass", "99.0"), "held against the number under its first name")
        self.assertFalse(above("everglass", "1.0"))
        self.assertFalse(above("nobody", "9.9"), "no last version, nothing to hold it against")

    # An Arch PC: Elite 3.0 and Wheelguard 1.15.2 are above the last releases, Spawn is the last one. Elite's
    # repository also lists a package Elite never had, and Spawn's lists one that the system's own has too.
    ARCH = ('pacman() {\n    case "$1" in\n'
            '        -Q) case "$2" in elite) echo "elite ${ELITE:-3.0-1}" ;; spawn) echo "spawn 1.8.3-1" ;;\n'
            '                wheelguard) echo "wheelguard 1.15.2-1" ;; elite-tools) echo "elite-tools 1.0-1" ;;\n'
            '                *) return 1 ;; esac ;;\n'
            '        -Sl) printf "%s\\n" "core bash 5.3-1 [installed]" "elite elite 3.0-1 [installed]" \\\n'
            '                 "elite elite-tools 1.0-1 [installed]" "elite elite-more 1.0-1" \\\n'
            '                 "spawn spawn 1.8.3-1 [installed]" "spawn glibc 9-1 [installed: 2.42-1]" \\\n'
            '                 "core glibc 2.42-1 [installed]" ;;\n'
            '    esac\n}\n'
            'vercmp() { if dpkg --compare-versions "$1" gt "$2"; then echo 1; else echo 0; fi; }\n')
    NOW = "B" * 40

    def look(self, keys: str, noted: str | None = None, sudo_sh: str = 'shift; sh "$@"',
             elite: str = "3.0-1") -> tuple[subprocess.CompletedProcess, str | None]:
        """Runs look_before on that Arch PC. `keys`: what pacman-key answers. `noted`: what an earlier run
        wrote down. Returns the run, and what is written down afterwards (None: nothing)."""
        with tempfile.TemporaryDirectory() as d:
            record = Path(d, "elite", "key-change")
            if noted is not None:
                record.parent.mkdir()
                record.write_text(noted)
            sudo = ('sudo() {\n    case "$1" in\n        cat) cat "$2" ;;\n        sh) ' + sudo_sh + ' ;;\n'
                    '        pacman-key) ' + keys + ' ;;\n    esac\n}\n')
            done = run_sh(f'family=arch\nREPO=x/y\nFPR={self.NOW}\nRETIRED={self.OLD}\nLAST="{self.LAST}"\n'
                          f'NOTED={record}\nELITE={elite}\nstrange="" others="" mustgo=""\n'
                          f'MODULES="{" ".join(MODULES)}"\nPACKAGES="{" ".join(PACKAGES)}"\n'
                          + one_line("origin_of")
                          + one_line("fail") + one_line("warn") + one_line("is_strange") + one_line("note_strange")
                          + one_line("must_go") + one_line("note_other") + self.ARCH + sudo
                          + function("full_version") + function("version_here") + function("newer")
                          + function("above_last") + function("find_others") + function("look_before")
                          + 'look_before\necho "strange:$strange|mustgo:$mustgo|others:$others"\n')
            return done, record.read_text() if record.exists() else None

    @unittest.skipUnless(shutil.which("dpkg"), "no dpkg")
    def test_it_is_found_and_written_down_on_a_pc_that_still_trusts_the_retired_key(self):
        done, noted = self.look(f'echo "      {self.OLD}"')
        self.assertEqual((done.returncode, done.stdout.strip()),
                         (0, "strange: elite wheelguard|mustgo: elite wheelguard|others: elite-tools"), done.stderr)
        self.assertIn("Careful: this PC has a version of elite wheelguard that was never one of Elite's releases",
                      done.stderr)
        self.assertIn("(unless you built it yourself)", done.stderr)
        self.assertIn("Careful: this PC has a package that is not Elite's, from one of Elite's repositories: "
                      "elite-tools", done.stderr)
        # Written down before anything is changed, for a run that stops half way and for the next one.
        self.assertEqual(noted, "strange elite 3.0-1\nstrange wheelguard 1.15.2-1\nother elite-tools\n")

    @unittest.skipUnless(shutil.which("dpkg"), "no dpkg")
    def test_a_pc_that_has_moved_is_not_told_that_the_new_keys_releases_are_strange(self):
        done, noted = self.look(f'echo "      {self.NOW}"')
        self.assertEqual((done.returncode, done.stdout.strip(), done.stderr),
                         (0, "strange:|mustgo:|others:", ""))
        self.assertIsNone(noted, "nothing found, nothing written")

    @unittest.skipUnless(shutil.which("dpkg"), "no dpkg")
    def test_a_pc_that_was_given_todays_key_by_hand_is_not_told_so_either(self):
        # Both keys: somebody added the new one by hand. What is here may be today's releases. The package
        # that only Elite's repository lists is named all the same.
        done, noted = self.look(f'echo "      {self.OLD}"; echo "      {self.NOW}"')
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "strange:|mustgo:|others: elite-tools"),
                         done.stderr)
        self.assertNotIn("has a version of", done.stderr)
        self.assertEqual(noted, "other elite-tools\n")

    @unittest.skipUnless(shutil.which("dpkg"), "no dpkg")
    def test_what_an_earlier_run_wrote_down_is_not_lost_when_the_key_is_gone(self):
        before = "strange elite 3.0-1\nstrange wheelguard 1.15.2-1\nother elite-tools\nother elite-gone\n"
        done, noted = self.look(f'echo "      {self.NOW}"', noted=before)
        self.assertEqual((done.returncode, done.stdout.strip()),
                         (0, "strange: elite wheelguard|mustgo: elite wheelguard|others: elite-tools"), done.stderr)
        self.assertIn("Careful: when this command ran before, it found a version of elite wheelguard on this PC "
                      "that was never one of Elite's releases", done.stderr)
        self.assertIn("not Elite's, from one of Elite's repositories: elite-tools", done.stderr)
        self.assertEqual(noted, before, "nothing is written twice")
        # The package was replaced since: still said, but no longer one that has to go.
        done, noted = self.look(f'echo "      {self.NOW}"', noted=before, elite="4.0-1")
        self.assertEqual(done.stdout.strip(), "strange: elite wheelguard|mustgo: wheelguard|others: elite-tools")

    @unittest.skipUnless(shutil.which("dpkg"), "no dpkg")
    def test_it_stops_before_any_change_when_it_can_not_write_that_down(self):
        done, noted = self.look(f'echo "      {self.OLD}"', sudo_sh="return 1")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("could not be written down. Nothing was changed.", done.stderr)

    def test_a_list_of_keys_that_can_not_be_read_stops_it(self):
        done, _ = self.look("return 1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("could not be read. Nothing was changed.", done.stderr)

    def test_each_package_is_judged_by_itself(self):
        look = function("look_before")
        # Fedora by the package's signature, Ubuntu by the copy of the key that the package brought (one old
        # copy no longer makes the other seven suspect), Arch only while today's key is not trusted yet.
        self.assertIn('fedora) [ -n "$(signed_by_retired "$lb")" ] || continue ;;', look)
        self.assertIn('debian) own="/usr/share/keyrings/$(origin_of "$lb").asc"\n', look)
        self.assertIn('[ ! -f "$own" ] || [ "$(key_fprs "$own")" != "$FPR" ] || continue ;;', look)
        self.assertIn('case "$keys" in *"$FPR"*) ;; *) judged="$trusts_old" ;; esac', look)
        self.assertIn('arch)   [ -n "$judged" ] || continue ;;', look)
        # ...and all of it before the first change that the install makes.
        self.assertNotRegex(look, r"sudo (install|rm|rpmkeys|pacman-key --delete|dnf|apt-get|pacman -S)")

    def test_ubuntu_a_package_named_elite_that_no_other_repository_offers(self):
        """find_others on Ubuntu, with stand-ins that answer as dpkg-query and apt-cache do."""
        policy = {
            # from Elite's repository, and nowhere else
            "elite-tools": " *** 1.0 500\n        500 https://djshiye.github.io/Elite/apt/gnome51 ./ Packages\n"
                           "        100 /var/lib/dpkg/status\n",
            # in no repository at all any more
            "elite-gone": " *** 2.0-1 100\n        100 /var/lib/dpkg/status\n",
            # Ubuntu's own package of that name, in the version that is installed
            "elite-fonts": "     3.1-1 500\n        500 https://djshiye.github.io/Elite/apt/gnome51 ./ Packages\n"
                           " *** 3.0-1 500\n"
                           "        500 http://archive.ubuntu.com/ubuntu stonking/universe amd64 Packages\n"
                           "        100 /var/lib/dpkg/status\n",
        }
        with tempfile.TemporaryDirectory() as d:
            Path(d, "dpkg-query").write_text("#!/bin/sh\nprintf '%s\\n' 'installed elite-tools' 'installed elite-gone' "
                                             "'installed elite-fonts' 'config-files elite-old'\n")
            top = "  Installed: x\n  Candidate: x\n  Version table:\n"
            cases = "".join(f"    {name}) printf '%s' '{name}:\n{top}{table}' ;;\n" for name, table in policy.items())
            Path(d, "apt-cache").write_text('#!/bin/sh\n[ "$1" = policy ] || exit 2\ncase "$2" in\n' + cases + "esac\n")
            for tool in ("dpkg-query", "apt-cache"):
                Path(d, tool).chmod(0o755)

            def others(trusts_old: str) -> str:
                done = subprocess.run(
                    ["sh", "-c", f'set -eu\nfamily=debian\nMODULES=""\nothers=""\ntrusts_old={trusts_old}\n'
                     + one_line("note_other") + function("find_others") + 'find_others\necho "others:$others"\n'],
                    capture_output=True, text=True, check=False, env={"PATH": d + ":" + os.environ["PATH"]})
                self.assertEqual(done.returncode, 0, done.stderr)
                return done.stdout.strip()
            self.assertEqual(others("yes"), "others: elite-tools elite-gone")
            self.assertEqual(others('""'), "others:", "only looked for on a PC that still trusts a retired key")

    def test_the_whole_version_on_each_system(self):
        def full(family: str, tool: str) -> str:
            done = run_sh(f"family={family}\n{tool}\n" + function("full_version") + "full_version spawn\n")
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout.strip()
        self.assertEqual(full("fedora", 'rpm() { echo "1.8.3-1.fc45"; }'), "1.8.3-1.fc45")
        self.assertEqual(full("fedora", 'rpm() { echo "package spawn is not installed"; return 1; }'), "")
        deb = 'dpkg_query() { case "$*" in *Status*) echo %s ;; *) echo %s ;; esac; }\nalias dpkg-query=dpkg_query'
        self.assertEqual(full("debian", deb % ("installed", "0.5.0-1+gnome51")), "0.5.0-1+gnome51")
        self.assertEqual(full("debian", deb % ("config-files", "1.0-1")), "")
        self.assertEqual(full("arch", 'pacman() { echo "spawn 1.8.3-1"; }'), "1.8.3-1")
        self.assertEqual(full("arch", "pacman() { return 1; }"), "")

    def last_words(self, found: str, family: str = "arch") -> tuple[subprocess.CompletedProcess, bool]:
        """Runs last_words after a run that found that. Returns the run, and whether what was written down
        is still there."""
        with tempfile.TemporaryDirectory() as d:
            record = Path(d, "key-change")
            record.write_text("strange spawn 9-1\n")
            done = run_sh(f'REPO=x/y\nfamily={family}\nRETIRED={self.OLD}\nNOTED={record}\n'
                          'strange="" others="" waits="" unsure=""\nsudo() { "$@"; }\n' + found + "\n"
                          + one_line("warn") + function("last_words") + "last_words\necho went on\n")
            return done, record.exists()

    def test_a_run_that_left_something_behind_ends_badly(self):
        for found, word in (('waits=" spawn"', "Not finished: spawn"), ('unsure=" spawn"', "Not checked: spawn"),
                            ('others=" elite-tools"', "not a package of Elite's: elite-tools")):
            done, kept = self.last_words(found)
            self.assertEqual((done.returncode, done.stdout), (1, ""), found)
            self.assertIn(word, done.stderr)
            self.assertTrue(kept, "what was written down stays until a run has ended well")
        fine, kept = self.last_words("")
        self.assertEqual((fine.returncode, fine.stdout.strip(), fine.stderr), (0, "went on", ""))
        self.assertFalse(kept)
        told, kept = self.last_words('strange=" spawn"')
        self.assertEqual((told.returncode, told.stdout.strip()), (0, "went on"))
        self.assertIn("Careful: a version of spawn was on this PC", told.stderr)
        self.assertNotIn("in its place now", told.stderr, "it may say 'Not finished' for that package next")
        self.assertFalse(kept, "said in a run that ended well: it can go")

    def test_it_says_how_to_take_off_a_package_that_is_not_elites(self):
        for family, command in (("fedora", "dnf remove"), ("debian", "apt-get purge"), ("arch", "pacman -R")):
            done, _ = self.last_words('others=" elite-tools elite-more"', family)
            self.assertEqual(done.returncode, 1)
            self.assertIn(f"\n  sudo {command} elite-tools elite-more\n", done.stderr)

    def test_with_no_retired_key_the_last_words_are_none(self):
        done = run_sh('RETIRED=""\nwaits=" spawn"\n' + function("last_words") + "last_words\necho went on\n")
        self.assertEqual((done.returncode, done.stdout.strip(), done.stderr), (0, "went on", ""))

    def test_it_is_never_called_done_then(self):
        self.assertEqual(INSTALL.count('say "Elite is installed.'), 1)
        self.assertIn('[ -n "$waits$unsure$others" ] || say "Elite is installed.', INSTALL)
        self.assertIn('[ -n "$waits$unsure$others" ] || say "Updates come with your normal system update."', INSTALL)
        # A package that is not Elite's counts only while it is on the PC.
        self.assertIn('[ -z "$(full_version "$o")" ] || still="$still $o"', function("install_elite"))
        # Both ways to install end with the last words: from the repository, and built here.
        self.assertRegex(INSTALL, r'install_elite "\$pkg"\n    last_words\n    exit 0\n')
        self.assertRegex(INSTALL, r"install_elite repo\n.*\nlast_words\n\Z")

    def test_the_guide_gives_the_words_the_command_says(self):
        for words in ("Not finished", "Not checked", "Also on this PC, and not a package of Elite's",
                      "was on this PC that was never one of Elite's releases"):
            self.assertIn(words, INSTALL.replace("$strange ", "… ").replace("of$strange", "of …"))
            self.assertIn(words, GUIDE)

    def test_no_package_of_elites_has_an_epoch(self):
        # version_here() counts on it: with an epoch, a package is taken for somebody else's.
        self.assertNotRegex((ROOT / "packaging/elite.spec").read_text(), r"(?mi)^Epoch:")
        self.assertNotRegex((ROOT / "packaging/arch/PKGBUILD").read_text(), r"(?m)^epoch=")
        self.assertNotRegex((ROOT / "packaging/deb/control.in").read_text(), r"(?m)^Version: *\d+:")


class TheRehearsalInTheChecks(unittest.TestCase):
    def test_it_runs_on_the_three_systems_when_the_install_command_changes(self):
        wf = (ROOT / ".github/workflows/key-change.yml").read_text()
        self.assertIn("bash tests/smoke/keychange/run.sh", wf)
        for path in ('"install.sh"', '"docs/SIGNING.md"', '"tests/smoke/keychange/**"', '"packaging/repo_index.py"'):
            self.assertIn(path, wf)
        packages = (ROOT / ".github/workflows/packages.yml").read_text()
        for image in re.findall(r"image: (\S+@sha256:[0-9a-f]{64})", wf):
            self.assertIn(image, packages, "the same pinned systems as the package checks")
        self.assertEqual(len(re.findall(r"image: \S+@sha256:[0-9a-f]{64}", wf)), 3)


if __name__ == "__main__":
    unittest.main()
