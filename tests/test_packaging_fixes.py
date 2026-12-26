"""Packaging bugs found in the December 2026 bug hunt: each test failed before its fix.

    python3 -I -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"
SITE = "https://djshiye.github.io/Elite"


class UbuntuMovesToNewerGnome(unittest.TestCase):
    """Ubuntu 26.04 -> 26.10: Elite's source follows GNOME, and the GNOME 51 build ranks higher."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="elite-postinst-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.etc = self.tmp / "etc/apt"
        self.share = self.tmp / "usr/share/elite/apt"
        (self.etc / "sources.list.d").mkdir(parents=True)
        self.share.mkdir(parents=True)
        shutil.copy(PKG / "deb/elite.sources", self.share / "elite.sources")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        # postinst with its absolute paths moved into the temporary folder
        text = (PKG / "deb/postinst").read_text()
        text = text.replace("/etc/apt/", f"{self.etc}/").replace("/usr/share/elite/apt", str(self.share))
        text = text.replace("/var/lib/elite", str(self.tmp / "var/lib/elite"))
        self.postinst = self.tmp / "postinst"
        self.postinst.write_text(text)
        self.source = self.etc / "sources.list.d/elite.sources"

    def gnome(self, version: str) -> None:
        q = self.bin / "dpkg-query"
        q.write_text(f"#!/bin/sh\nprintf '%s' '{version}'\n")
        q.chmod(0o755)

    def run_postinst(self, *args) -> subprocess.CompletedProcess:
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}")
        return subprocess.run(["sh", str(self.postinst), *args], env=env, capture_output=True, text=True,
                              check=True)

    def test_source_moves_to_gnome51_after_the_upgrade(self):
        shutil.copy(self.share / "elite.sources", self.source)
        self.gnome("51.0-0ubuntu2")
        self.run_postinst("triggered", "/usr/bin/gnome-shell")
        self.assertIn(f"URIs: {SITE}/apt/gnome51/\n", self.source.read_text())
        self.assertEqual(self.source.stat().st_mode & 0o777, 0o644)
        # And nothing else in the file changed.
        self.assertEqual(re.sub(r"(?m)^URIs: .*$", "", self.source.read_text()),
                         re.sub(r"(?m)^URIs: .*$", "", (self.share / "elite.sources").read_text()))

    def test_epoch_and_same_gnome(self):
        shutil.copy(self.share / "elite.sources", self.source)
        before = self.source.read_text()
        self.gnome("1:50.1-0ubuntu1")
        self.run_postinst("triggered", "/usr/bin/gnome-shell")
        self.assertEqual(self.source.read_text(), before)

    def test_a_source_turned_off_by_the_release_upgrade_still_moves_and_stays_off(self):
        # do-release-upgrade turns third-party deb822 sources off with "Enabled: no".
        self.source.write_text((self.share / "elite.sources").read_text() + "Enabled: no\n")
        self.gnome("51.0-0ubuntu2")
        self.run_postinst("triggered", "/usr/bin/gnome-shell")
        text = self.source.read_text()
        self.assertIn(f"URIs: {SITE}/apt/gnome51/\n", text)
        self.assertIn("Enabled: no\n", text)

    def test_a_source_you_changed_is_left_alone(self):
        self.source.write_text((self.share / "elite.sources").read_text() + "Architectures: amd64\n")
        before = self.source.read_text()
        self.gnome("51.0-0ubuntu2")
        self.run_postinst("triggered", "/usr/bin/gnome-shell")
        self.assertEqual(self.source.read_text(), before)

    def test_a_gnome_without_an_elite_repository_is_left_alone(self):
        shutil.copy(self.share / "elite.sources", self.source)
        before = self.source.read_text()
        self.gnome("52.0-0ubuntu1")
        self.run_postinst("triggered", "/usr/bin/gnome-shell")
        self.assertEqual(self.source.read_text(), before)

    def test_a_build_for_another_gnome_never_points_apt_at_a_missing_repository(self):
        # A --from-source build for GNOME 52 ships no source: your working one is kept.
        shutil.copy(self.share / "elite.sources", self.source)
        before = self.source.read_text()
        (self.share / "elite.sources").unlink()
        self.run_postinst("configure", "0.1.1-1")
        self.assertEqual(self.source.read_text(), before)
        self.source.unlink()
        self.run_postinst("configure")                         # first install: nothing to put there
        self.assertFalse(self.source.exists())

    def test_the_old_pin_is_brought_up_to_date_for_the_module_packages(self):
        # Elite 0.1.4 and older pinned only "elite"; the module packages (elite-<module>) need the new pin.
        (self.etc / "preferences.d").mkdir()
        shutil.copy(PKG / "deb/elite.pref", self.share / "elite.pref")
        pref = self.etc / "preferences.d/elite.pref"
        old = ("# Only the elite package is ever taken from the Elite repository.\n"
               "Package: *\nPin: release o=Elite\nPin-Priority: -1\n\n"
               "Package: elite\nPin: release o=Elite\nPin-Priority: 500\n")
        pref.write_text(old)
        self.run_postinst("configure", "0.1.4-1")
        self.assertEqual(pref.read_text(), (PKG / "deb/elite.pref").read_text())
        self.assertIn("Package: elite elite-*\n", pref.read_text())
        # A pin you changed yourself stays as you made it.
        mine = old.replace("Pin-Priority: 500", "Pin-Priority: 990")
        pref.write_text(mine)
        self.run_postinst("configure", "0.1.4-1")
        self.assertEqual(pref.read_text(), mine)

    def test_the_package_asks_for_the_trigger_and_ranks_the_gnome51_build_higher(self):
        build = (PKG / "deb/build-deb.sh").read_text()
        self.assertIn('install -m644 packaging/deb/triggers "$root/DEBIAN/triggers"', build)
        self.assertIn("interest-noawait /usr/bin/gnome-shell", (PKG / "deb/triggers").read_text())
        self.assertIn('debver="$ver-1+gnome$shell_major"', build)
        self.assertIn('deb="$out/elite_${debver}_${arch}.deb"', build)
        release = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertIn('in/ubuntu-gnome51/elite_"$VERSION"-1+gnome51_amd64.deb', release)
        self.assertNotIn('apt-get download "elite=${TAG#v}-1"', (ROOT / ".github/workflows/repo.yml").read_text())
        if shutil.which("dpkg"):
            subprocess.run(["dpkg", "--compare-versions", "0.1.1-1+gnome51", "gt", "0.1.1-1"], check=True)
            subprocess.run(["dpkg", "--compare-versions", "0.1.2-1", "gt", "0.1.1-1+gnome51"], check=True)


class ArchRemoveCleansUp(unittest.TestCase):
    """install.sh --remove on Arch takes out the blocks it added ([elite] and the modules'), and nothing else."""

    def awk_program(self) -> str:
        text = (ROOT / "install.sh").read_text()
        m = re.search(r"awk -v name=\"\[\$1\]\" -v server=\"Server = \$2\""
                      r" -v too=\"\$GLASS_TOO\" '\n(.*?)' /etc/pacman.conf", text, re.S)
        self.assertIsNotNone(m, "the awk step is missing from install.sh")
        return m.group(1)

    def clean(self, conf: str, name: str = "elite", server: str = f"{SITE}/arch") -> str:
        return subprocess.run(["awk", "-v", f"name=[{name}]", "-v", f"server=Server = {server}",
                               "-v", "too=Server = https://djshiye.github.io/everglass/arch", self.awk_program()],
                              input=conf, capture_output=True, text=True, check=True).stdout

    def test_the_block_install_sh_wrote_goes(self):
        before = "[options]\nHoldPkg = pacman\n\n[extra]\nInclude = /etc/pacman.d/mirrorlist\n"
        added = before + f"\n[elite]\nSigLevel = Required DatabaseRequired\nServer = {SITE}/arch\n"
        self.assertEqual(self.clean(added), before)

    def test_a_block_someone_changed_stays(self):
        conf = f"[options]\n\n[elite]\nSigLevel = Optional\nServer = {SITE}/arch\n[core]\nInclude = x\n"
        self.assertEqual(self.clean(conf), conf)

    def test_a_module_block_goes_by_its_own_name_and_server(self):
        server = "https://djshiye.github.io/SoundMix/arch"
        before = "[options]\n\n[core]\nInclude = x\n"
        block = f"\n[soundmix]\nSigLevel = Required DatabaseRequired\nServer = {server}\n"
        both = before + f"\n[elite]\nSigLevel = Required DatabaseRequired\nServer = {SITE}/arch\n" + block
        self.assertEqual(self.clean(both, "soundmix", server),
                         before + f"\n[elite]\nSigLevel = Required DatabaseRequired\nServer = {SITE}/arch\n")
        self.assertEqual(self.clean(before + block, "elite"), before + block)   # another name stays

    def test_install_sh_removes_the_key_too(self):
        # (and any key that signed before it: RETIRED)
        self.assertIn('for k in $FPR $RETIRED; do sudo pacman-key --delete "$k"', (ROOT / "install.sh").read_text())

    def test_the_package_adds_the_same_blocks_install_sh_removes(self):
        # elite.install writes "Server = https://djshiye.github.io/<site>/arch" for each module, which is
        # exactly what install.sh's module_url gives drop_pacman_block.
        install = (PKG / "arch/elite.install").read_text()
        script = (ROOT / "install.sh").read_text()
        sites = dict(re.findall(r"([a-z-]+):(\S+)", " ".join(re.findall(r'"([^"]*:[^"]*)"', re.search(
            r"split\((.*?), pairs", install, re.S).group(1)))))
        self.assertEqual(sites.pop("elite"), "Elite")
        self.assertEqual(sorted(sites),
                         sorted([*re.search(r'^MODULES="([^"]*)"', script, re.M).group(1).split(), "everbar"]))
        self.assertIn("drop_pacman_block everbar https://djshiye.github.io/Everbar/arch ", script)
        for module, site in sites.items():
            out = subprocess.run(["sh", "-c", script_function(script, "module_url") + f'\nmodule_url {module} arch'],
                                 capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(out, f"https://djshiye.github.io/{site}/arch")


def script_function(text: str, name: str) -> str:
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.S | re.M)
    assert m, name
    return m.group(0)


class CtrlCLeavesNoTemporarySource(unittest.TestCase):
    @unittest.skipUnless(shutil.which("dash"), "needs dash, Ubuntu's sh")
    def test_the_exit_trap_runs_when_interrupted(self):
        text = (ROOT / "install.sh").read_text()
        trap = re.search(r"^trap 'exit 130' INT TERM HUP$", text, re.M)
        self.assertIsNotNone(trap)
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / "setup-source"
            script = Path(tmp) / "t.sh"
            script.write_text(f"mark={mark}\n: > \"$mark\"\ntrap 'rm -f \"$mark\"' EXIT\n{trap.group(0)}\n"
                              "echo ready\nsleep 30\n")
            p = subprocess.Popen(["dash", str(script)], stdout=subprocess.PIPE, text=True,
                                 start_new_session=True)
            self.assertEqual(p.stdout.readline().strip(), "ready")
            time.sleep(0.3)                       # Ctrl-C while the shell waits on a command (apt-get)
            os.killpg(p.pid, signal.SIGINT)
            p.wait(10)
            p.stdout.close()
            self.assertFalse(mark.exists(), "the temporary source was left behind")


if __name__ == "__main__":
    unittest.main()
