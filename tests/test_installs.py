"""Installing, removing and installing again; and one repository being away.

    python3 -I -m unittest discover -s tests -v

tests/smoke/install does the same with the real package managers. These are the parts that run anywhere.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"
SITES = {"elite": "Elite", "fedora-glass": "fedora-glass", "trayicons": "trayicons", "soundmix": "SoundMix",
         "clipperino": "clipperino", "spawn": "spawn", "wheelguard": "wheelguard", "everbar": "Everbar"}
SIG = "SigLevel = Required DatabaseRequired\n"
PLAIN = "[options]\nHoldPkg = pacman glibc\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n"


NEW = "Server = https://djshiye.github.io/everglass/arch\n"        # Everglass's second address


def block(name: str, kept: bool = True, new: bool = True) -> str:
    out = f"\n[{name}]\n{SIG}Server = https://djshiye.github.io/{SITES[name]}/arch\n"
    out += NEW if new and name == "fedora-glass" else ""
    return out + (f"Server = file:///var/lib/elite/arch/{name}\n" if kept else "")


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="elite-installs-"))
        self.addCleanup(shutil.rmtree, self.tmp)

    def sh(self, text: str, *args: str, shell: str = "sh") -> str:
        """A package script, with this folder for the system's root."""
        for path in ("/etc/pacman.conf", "/var/lib/", "/usr/share/elite/", "/usr/libexec/", "/etc/apt/"):
            text = re.sub(rf"(?<![\w/.])(?<!file://){re.escape(path)}", f"{self.tmp}{path}", text)
        script = self.tmp / "script"
        script.write_text(text)
        return subprocess.run([shell, str(script), *args], check=True, capture_output=True, text=True).stdout


@unittest.skipUnless(shutil.which("bash"), "needs bash, which runs pacman's scripts")
class ArchRepositories(Temp):
    def setUp(self):
        super().setUp()
        (self.tmp / "etc").mkdir()
        self.conf = self.tmp / "etc/pacman.conf"

    def run_install(self, function: str, before: str) -> str:
        self.conf.write_text(before)
        self.sh((PKG / "arch/elite.install").read_text() + f"\n{function}\n", shell="bash")
        return self.conf.read_text()

    def test_blocks_of_an_older_elite_get_the_second_server(self):
        old = PLAIN + "".join(block(n, kept=False, new=False) for n in SITES)
        new = PLAIN + "".join(block(n) for n in SITES)
        self.assertEqual(self.run_install("post_upgrade", old), new)
        self.assertEqual((self.tmp / "etc/pacman.conf.elite-backup").read_text(), old)
        self.assertEqual(self.run_install("post_upgrade", new), new)            # once

    def test_everglass_gets_its_new_address_in_each_kind_of_block(self):
        rest = "".join(block(n) for n in SITES if n != "fedora-glass")
        want = PLAIN + rest + block("fedora-glass")
        for kept in (True, False):
            for new in (True, False):                     # (its own package adds it too, and either may be first)
                with self.subTest(kept=kept, new=new):
                    before = PLAIN + rest + block("fedora-glass", kept, new)
                    self.assertEqual(self.run_install("post_upgrade", before), want)
        # The block in Everglass's own guide. Elite writes none of that name, so it keeps no list for it.
        guide = block("fedora-glass", kept=False, new=False).replace("[fedora-glass]", "[everglass]")
        self.assertEqual(self.run_install("post_upgrade", want + guide), want + guide + NEW)
        self.assertEqual(self.run_install("post_upgrade", want + guide + NEW), want + guide + NEW)
        mine = PLAIN + rest + block("fedora-glass", kept=False, new=False) + "Server = https://mine/\n"
        self.assertEqual(self.run_install("post_upgrade", mine), mine)

    def test_the_installer_adds_the_same_address(self):
        text = (ROOT / "install.sh").read_text()
        functions = "".join(re.search(rf"^{f}\(\) \{{.*?^\}}\n", text, re.S | re.M).group(0)
                            for f in ("put_pacman_conf", "both_glass_servers"))
        too = re.search(r"^GLASS_TOO=.*\n", text, re.M).group(0)
        script = 'sudo() { "$@"; }\n' + too + functions + "both_glass_servers\n"
        guide = block("fedora-glass", kept=False, new=False).replace("[fedora-glass]", "[everglass]")
        for before, after in ((block("fedora-glass", new=False) + guide, block("fedora-glass") + guide + NEW),
                              (block("fedora-glass") + guide + NEW, block("fedora-glass") + guide + NEW),
                              (guide + "Server = https://mine/\n", guide + "Server = https://mine/\n")):
            self.conf.write_text(PLAIN + before + block("spawn"))
            self.sh(script)
            self.assertEqual(self.conf.read_text(), PLAIN + after + block("spawn"))

    def test_missing_blocks_are_added(self):
        self.assertEqual(self.run_install("post_install", PLAIN + block("elite")),
                         PLAIN + "".join(block(n) for n in SITES))

    def test_without_elites_own_block_nothing_happens(self):
        self.assertEqual(self.run_install("post_install", PLAIN), PLAIN)

    def test_what_you_changed_stays(self):
        yours = (PLAIN + block("elite") + "\n#[spawn]\n#Server = https://djshiye.github.io/spawn/arch\n"
                 + "\n[wheelguard]\nSigLevel = Required\nServer = https://djshiye.github.io/wheelguard/arch\n"
                 + "\n[trayicons]\n" + SIG
                 + "Server = https://djshiye.github.io/trayicons/arch\nServer = https://mine/\n"
                 + block("soundmix") + block("clipperino") + block("fedora-glass") + block("everbar"))
        self.assertEqual(self.run_install("post_upgrade", yours), yours)

    def test_remove_takes_both_kinds_of_block_and_leaves_the_rest(self):
        """install.sh --remove, on what install.sh and the package write."""
        text = (ROOT / "install.sh").read_text()
        functions = "".join(re.search(rf"^{f}\(\) \{{.*?^\}}\n", text, re.S | re.M).group(0) for f in
                            ("module_url", "add_pacman_block", "put_pacman_conf", "drop_pacman_block"))
        too = re.search(r"^GLASS_TOO=.*\n", text, re.M).group(0)
        prelude = 'sudo() { "$@"; }\nsay() { :; }\n' + too + functions

        def each(function):
            return (f"{function} elite https://djshiye.github.io/Elite/arch\n"
                    "for m in fedora-glass trayicons soundmix clipperino spawn wheelguard everbar; do\n"
                    f'    {function} "$m" "$(module_url "$m" arch)"\ndone\n')
        self.conf.write_text(PLAIN)
        self.sh(prelude + each("add_pacman_block"))
        self.assertEqual(self.conf.read_text(), PLAIN + "".join(block(n) for n in SITES))
        drop = prelude + each("drop_pacman_block")
        for kept, new in ((True, True), (True, False), (False, True), (False, False)):
            mine = "\n[mine]\nServer = file:///srv/x\n"
            self.conf.write_text(PLAIN + "".join(block(n, kept, new) for n in SITES) + mine)
            self.sh(drop)
            self.assertEqual(self.conf.read_text(), PLAIN + mine)

        added = PLAIN + block("spawn") + "Usage = Sync\n" + block("wheelguard") + "# mine\n[x]\n"
        self.conf.write_text(added)                                             # a block with a line of yours stays
        self.sh(drop)
        self.assertEqual(self.conf.read_text(), PLAIN + block("spawn") + "Usage = Sync\n# mine\n[x]\n")
        self.assertEqual((self.conf.parent / "pacman.conf.elite-backup").read_text(), added)
        self.assertEqual(sorted(p.name for p in self.conf.parent.glob("pacman.conf*")),
                         ["pacman.conf", "pacman.conf.elite-backup"])

    def test_the_last_good_lists_are_kept(self):
        conf = PLAIN + block("elite") + block("spawn") + block("soundmix", kept=False)
        self.conf.write_text(conf.replace("file://", f"file://{self.tmp}"))
        sync, keep = self.tmp / "var/lib/pacman/sync", self.tmp / "var/lib/elite/arch"
        sync.mkdir(parents=True)
        script = (PKG / "arch/keep-repo-lists.sh").read_text()
        for name in ("elite", "spawn", "soundmix", "core"):
            (sync / f"{name}.db").write_text(f"{name} 1")
            (sync / f"{name}.db.sig").write_text("sig 1")
        (sync / "elite.db.sig").unlink()                                        # half a list is no list
        self.sh(script)
        self.assertEqual(sorted(p.name for p in keep.iterdir()), ["spawn"])
        self.assertEqual((keep / "spawn/spawn.db").read_text(), "spawn 1")
        # Without a date, or pacman takes it once and then no more (it asks for a newer one than it has).
        self.assertEqual([p.stat().st_mtime for p in (keep / "spawn").iterdir()], [0, 0])
        # pacman reads them as another user
        self.assertEqual([oct(p.stat().st_mode & 0o777) for p in (keep, keep / "spawn", keep / "spawn/spawn.db")],
                         ["0o755", "0o755", "0o644"])
        (sync / "spawn.db").write_text("spawn 2")
        self.sh(script)
        self.assertEqual((keep / "spawn/spawn.db").read_text(), "spawn 2")
        self.assertEqual(sorted(p.name for p in keep.iterdir()), ["spawn"])

    def test_a_repository_that_was_just_added_gets_its_list(self):
        """Without one, pacman installs and removes nothing at all until the next system update."""
        conf = PLAIN + block("everbar") + block("spawn", kept=False)            # (one that isn't as Elite writes it)
        self.conf.write_text(conf.replace("file://", f"file://{self.tmp}"))
        sync, keep, bin_ = self.tmp / "var/lib/pacman/sync", self.tmp / "var/lib/elite/arch", self.tmp / "bin"
        sync.mkdir(parents=True)
        bin_.mkdir()
        (bin_ / "curl").write_text(f"""#!/bin/sh
while [ $# -gt 1 ]; do [ "$1" != -o ] || out="$2"; shift; done
echo "$1" >> {self.tmp}/asked
[ ! -e {self.tmp}/away ] || exit 22
echo "from $1" > "$out"
""")
        (bin_ / "pacman-key").write_text(f"#!/bin/sh\n[ $# = 3 ] && [ $1 = --verify ] && [ ! -e {self.tmp}/forged ]\n")
        for tool in bin_.iterdir():
            tool.chmod(0o755)
        script = f"PATH={bin_}:$PATH\n" + (PKG / "arch/keep-repo-lists.sh").read_text()
        site = "https://djshiye.github.io/Everbar/arch/everbar.db"
        for trouble in ("away", "forged"):                  # nothing is put in place, and pacman's answer stands
            (self.tmp / trouble).touch()
            self.assertIn("pacman -Syu", self.sh(script))
            self.assertEqual(list(sync.iterdir()), [])
            self.assertFalse(keep.exists())
            (self.tmp / trouble).unlink()
        self.assertEqual(self.sh(script), "")
        self.assertEqual((sync / "everbar.db").read_text(), f"from {site}\n")
        self.assertEqual((sync / "everbar.db.sig").read_text(), f"from {site}.sig\n")
        self.assertEqual(sorted(p.name for p in sync.iterdir()), ["everbar.db", "everbar.db.sig"])
        self.assertEqual(sorted(p.name for p in keep.iterdir()), ["everbar"])
        (self.tmp / "asked").unlink()
        self.sh(script)                                                         # once
        self.assertFalse((self.tmp / "asked").exists())


class WhenEliteCame(Temp):
    """The file `elite setup` goes by: written at a first install and after a removal, never at an update."""

    def setUp(self):
        super().setUp()
        self.mark = self.tmp / "var/lib/elite/installed"

    def after(self, *steps) -> bool:
        self.mark.unlink(missing_ok=True)
        for run, *args in steps:
            run(*args)
        return self.mark.exists()

    def test_ubuntu(self):
        def postinst(*args):
            self.sh((PKG / "deb/postinst").read_text(), "configure", *args)

        def postrm(how):
            self.sh((PKG / "deb/postrm").read_text(), how)
        self.assertTrue(self.after((postinst, "")))
        self.assertFalse(self.after((postinst, "0.5.0-1+gnome51")))
        postinst("")
        postrm("remove")
        self.assertFalse(self.mark.exists())
        self.assertTrue(self.after((postinst, "0.5.0-1+gnome51")))              # apt still knows the old number
        old = self.tmp / "var/lib/elite/apt-entry-removed"                      # all that Elite 0.5 left behind
        old.touch()
        self.assertTrue(self.after((postinst, "0.5.0-1+gnome51")))
        self.assertFalse(old.exists())
        self.assertFalse(self.after((postrm, "upgrade"), (postinst, "0.5.0-1+gnome51")))
        postrm("remove")
        postrm("purge")
        self.assertFalse((self.tmp / "var/lib/elite").exists())

    def test_fedora(self):
        spec = (PKG / "elite.spec").read_text()

        def scriptlet(name, count):
            text = re.search(rf"^%{name}\n(.*?)^%(?:preun|postun|posttrans|files)\b", spec, re.S | re.M).group(1)
            text = text.replace("%{_sharedstatedir}", "/var/lib").replace("/run/", f"{self.tmp}/")
            self.sh("set -e\n" + text, str(count))
        self.assertTrue(self.after((scriptlet, "post", 1)))
        self.assertFalse(self.after((scriptlet, "post", 2)))
        self.assertTrue(self.after((scriptlet, "post", 1), (scriptlet, "postun", 1)))
        self.assertFalse(self.after((scriptlet, "post", 1), (scriptlet, "postun", 0)))
        self.assertFalse((self.tmp / "var/lib/elite").exists())

    @unittest.skipUnless(shutil.which("bash"), "needs bash, which runs pacman's scripts")
    def test_arch(self):
        def step(name):
            self.sh((PKG / "arch/elite.install").read_text() + f"\n{name}\n", shell="bash")
        self.assertTrue(self.after((step, "post_install")))
        self.assertFalse(self.after((step, "post_upgrade")))
        self.assertFalse(self.after((step, "post_install"), (step, "post_remove")))
        self.assertFalse((self.tmp / "var/lib/elite").exists())


if __name__ == "__main__":
    unittest.main()
