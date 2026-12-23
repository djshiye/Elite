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
MODULES = "fedora-glass trayicons soundmix clipperino spawn wheelguard".split()
# Where each package puts its copy of the key on Fedora (Clipperino's has another name).
RPM_KEYS = ["elite", "fedora-glass", "spawn", "trayicons", "djshiye-clipperino", "wheelguard", "soundmix"]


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


class TheTwoLines(unittest.TestCase):
    def test_the_trusted_key_and_the_retired_ones_are_one_line_each(self):
        # The rehearsal swaps exactly these two lines, and so does the plan in the guide.
        fpr = re.findall(r'^FPR="([0-9A-F]{40})"$', INSTALL, re.M)
        retired = re.findall(r'^RETIRED="([0-9A-F ]*)"$', INSTALL, re.M)
        self.assertEqual(len(fpr), 1)
        self.assertEqual(len(retired), 1)
        self.assertEqual(len(re.findall(r"^(FPR|RETIRED)=", INSTALL, re.M)), 2)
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
        self.assertLess(body.index("sudo -v || fail"), body.index("renew_key_files"))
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
            for name in ("elite", "liquid-glass", "elite-setup", "elite-setup-spawn", "fedora", "spawnx", *MODULES):
                Path(cache, f"{name}-{hex16}", "pubring").mkdir(parents=True)
                for key in ("0123456789ABCDEF", "FEDCBA9876543210"):
                    Path(cache, f"{name}-{hex16}", "pubring", f"{key}.pub").write_text("key")
            Path(cache, "elite-notes").mkdir()
            script = ('set -eu\nsudo() { :; }\nMODULES="' + " ".join(MODULES) + '"\n'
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
