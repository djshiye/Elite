"""Elite 0.2.0 is a harness: its package ships no module and depends on Dino's six, each its own package.

    python3 -I -m unittest discover -s tests -v
"""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"


def modules(origin: str) -> list[str]:
    found = []
    for manifest in sorted((ROOT / "modules").glob("*/module.json")):
        if json.loads(manifest.read_text(encoding="utf-8")).get("origin") == origin:
            found.append(manifest.parent.name)
    return found


OWN = modules("own")
THIRD_PARTY = modules("third-party")
# Names of the standalone packages the old Elite replaced; none of them may be named as a relation.
OLD_NAMES = ["fedora-glass", "liquid-glass", "trayicons", "soundmix", "clipperino", "clipped", "spawn",
             "wheelguard", "gnome-shell-extension"]


class ModuleSplit(unittest.TestCase):
    def test_the_manifests_say_six_own_and_four_third_party(self):
        self.assertEqual(sorted(OWN), ["clipperino", "fedora-glass", "soundmix", "spawn", "trayicons", "wheelguard"])
        self.assertEqual(sorted(THIRD_PARTY), ["dash-to-panel", "deja-window", "extension-list", "just-perfection"])


class DependenciesNameEveryOwnModule(unittest.TestCase):
    """With the oldest version of each that Elite works with. Never a newest one: a module must be able to
    update without waiting for Elite, and on Arch a limit would stop the upgrade of the whole system."""

    def found(self) -> dict[str, dict[str, str]]:
        spec = (PKG / "elite.spec").read_text()
        control = (PKG / "deb/control.in").read_text()
        pkgbuild = (PKG / "arch/PKGBUILD").read_text()
        rpm = re.findall(r"^Requires:\s+(\S+.*?)\s*$", spec, re.M)
        deb = [d.strip() for d in re.search(r"^Depends:\s*(.*)$", control, re.M).group(1).split(",")]
        arch = re.findall(r"'([^']+)'", re.search(r"^depends=\((.*?)\)", pkgbuild, re.M | re.S).group(1))
        out = {}
        for kind, names, form in (("rpm", rpm, r"(\S+) >= ([0-9.]+)"), ("deb", deb, r"(\S+) \(>= ([0-9.]+)\)"),
                                  ("arch", arch, r"([^<>=]+)>=([0-9.]+)")):
            for m in THIRD_PARTY:
                self.assertFalse([n for n in names if m in n], kind)
            for m in OWN:
                self.assertEqual(len([n for n in names if re.match(rf"{m}\b", n)]), 1, f"{kind} {m}")
            pairs = dict(x.groups() for n in names if (x := re.fullmatch(form, n)))
            out[kind] = {m: pairs.get(m) for m in OWN}
        return out

    def test_every_system_asks_for_the_same_versions(self):
        found = self.found()
        self.assertNotIn(None, found["rpm"].values())
        self.assertEqual(found["rpm"], found["deb"])
        self.assertEqual(found["rpm"], found["arch"])
        # and `elite undo` offers nothing older, which the package manager would refuse
        code = (ROOT / "core/elite/moduleversion.py").read_text()
        self.assertEqual(ast.literal_eval(re.search(r"^MINIMUM = (\{.*?\})", code, re.M | re.S).group(1)), found["rpm"])


class NoStandalonePackageRelations(unittest.TestCase):
    """Nothing in the Elite package replaces, provides, conflicts with or obsoletes a module package."""

    def relation_lines(self, text: str, fields: str) -> list[str]:
        return re.findall(rf"^(?:{fields}):.*$", text, re.M)

    def test_none_in_the_rpm(self):
        spec = (PKG / "elite.spec").read_text()
        self.assertEqual(self.relation_lines(spec, "Obsoletes|Provides|Conflicts|Breaks|Supplements|Enhances"), [])
        self.assertNotIn("%triggerun", spec)
        self.assertNotIn("%triggerpostun", spec)
        self.assertNotIn("elite-hooks", spec)

    def test_none_in_the_deb(self):
        control = (PKG / "deb/control.in").read_text()
        self.assertEqual(self.relation_lines(control, "Breaks|Replaces|Provides|Conflicts"), [])

    def test_none_in_the_arch_package(self):
        pkgbuild = (PKG / "arch/PKGBUILD").read_text()
        self.assertEqual(re.findall(r"^(?:conflicts|replaces|provides)=", pkgbuild, re.M), [])

    def test_nothing_still_names_an_old_package_as_a_relation_in_the_scripts(self):
        for f in ("deb/postinst", "deb/postrm", "arch/elite.install"):
            text = (PKG / f).read_text()
            self.assertNotIn("Obsoletes", text, f)
            self.assertNotIn("elite-hooks", text, f)
            self.assertNotIn("guarded", text, f)


class EverbarsRepository(unittest.TestCase):
    """The next Elite depends on Everbar's package, so this one tells each system where it is."""

    SITE = "https://djshiye.github.io/Everbar/"

    def test_fedora(self):
        text = (PKG / "elite-modules.repo").read_text()
        self.assertEqual([ln for ln in text.splitlines() if ln.startswith("[")], ["[elite-bridge-everbar]"])
        for line in (f"baseurl={self.SITE}rpms/", "includepkgs=everbar", "gpgcheck=1", "repo_gpgcheck=1",
                     "gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite"):
            self.assertIn(line, text.splitlines())
        self.assertIn("/yum.repos.d/elite-modules.repo\n", (PKG / "elite.spec").read_text())

    def test_arch(self):
        install = (PKG / "arch/elite.install").read_text()
        for site in ("fedora-glass", "trayicons", "SoundMix", "clipperino", "spawn", "wheelguard", "Everbar"):
            self.assertIn(site, install)
        self.assertIn("SigLevel = Required DatabaseRequired", install)
        self.assertIn("post_upgrade", install)

    def test_ubuntu(self):
        """Elite's source for it, and its pin, are there until Everbar's package brings its own: apt reads none of its
        lists while two sources name one repository with two key files."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            ours, theirs = tmp / "usr/share/elite/apt", tmp / "usr/share/everbar/apt"
            ours.mkdir(parents=True)
            for f in ("elite-modules.sources", "elite-modules.pref"):
                shutil.copy(PKG / "deb" / f, ours)
            etc = tmp / "etc/apt"
            placed = (etc / "sources.list.d/elite-modules.sources", etc / "preferences.d/elite-modules.pref")
            script = tmp / "script"

            def run(name, *argv):
                text = (PKG / "deb" / name).read_text()
                for path in ("/etc/apt/", "/var/lib/elite", "/usr/share/elite/", "/usr/share/everbar/"):
                    text = text.replace(path, f"{tmp}{path}")
                script.write_text(text)
                subprocess.run(["sh", str(script), *argv], check=True, capture_output=True)
                return [p.exists() for p in placed]

            self.assertEqual(run("postinst", "configure", "0.9.3-1+gnome51"), [True, True])
            self.assertIn(f"URIs: {self.SITE}apt/\n", placed[0].read_text())
            self.assertIn("Signed-By: /usr/share/keyrings/elite.asc\n", placed[0].read_text())
            self.assertIn("Package: everbar\n", placed[1].read_text())
            theirs.mkdir(parents=True)
            (theirs / "everbar.sources").write_text("Types: deb\n")
            self.assertEqual(run("postinst", "triggered", f"{tmp}/usr/share/everbar/apt"), [False, False])
            self.assertEqual(run("postinst", "configure", "0.9.4-1+gnome51"), [False, False])
            shutil.rmtree(theirs)                                                     # Everbar was removed again
            self.assertEqual(run("postinst", "triggered", f"{tmp}/usr/share/everbar/apt"), [True, True])
            self.assertEqual(run("postrm", "remove"), [False, False])
        self.assertIn("interest-noawait /usr/share/everbar/apt\n", (PKG / "deb/triggers").read_text())


@unittest.skipUnless(shutil.which("glib-compile-schemas"), "needs glib-compile-schemas")
class InstallTreeShipsNoModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="elite-tree-")
        cls.dest = Path(cls.tmp) / "root"
        subprocess.run(["sh", str(PKG / "install-tree.sh"), str(cls.dest), "51"], cwd=ROOT, check=True,
                       capture_output=True, text=True)
        cls.files = sorted(str(p.relative_to(cls.dest)) for p in cls.dest.rglob("*") if p.is_file() or p.is_symlink())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_no_extension_schema_program_or_hook(self):
        self.assertFalse((self.dest / "usr/share/gnome-shell").exists())
        self.assertEqual([f for f in self.files if f.endswith(".gschema.xml")], [])
        self.assertFalse((self.dest / "usr/lib/elite").exists())
        for f in self.files:
            if f == "usr/libexec/elite-module-version":     # Elite's own, see UndoingAModulesUpdate
                continue
            self.assertFalse(f.startswith(("usr/libexec/", "etc/udev/", "usr/lib/udev/", "usr/lib/systemd/system/")), f)
            self.assertNotIn(f.split("/")[-1], ("soundmixd", "wheelguard-daemon"), f)

    def test_what_elite_itself_needs_is_there(self):
        for f in ("usr/bin/elite", "usr/bin/elite-app", "usr/share/elite/registry.json",
                  "usr/share/glib-2.0/schemas/90_elite.gschema.override",
                  "etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop"):
            self.assertIn(f, self.files)

    def test_gnome_runs_the_login_setup(self):
        # The rule in gnome-session (gsm_app_new): an autostart entry naming any phase but "Application"
        # is refused with a log line, and never started.
        text = (self.dest / "etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop").read_text()
        entry = dict(ln.split("=", 1) for ln in text.splitlines() if "=" in ln)
        self.assertEqual(entry["Exec"], "elite setup")
        self.assertIn(entry.get("X-GNOME-Autostart-Phase", "Application"), ("Application",))

    def test_systemd_keeps_your_computers_the_same_once_you_picked_a_folder(self):
        units = self.dest / "usr/lib/systemd/user"
        for kind in ("path", "timer"):
            link = units / f"graphical-session.target.wants/elite-same-setup.{kind}"
            self.assertEqual(link.readlink(), Path(f"../elite-same-setup.{kind}"))      # on from the start ...
        for kind in ("path", "timer", "service"):
            text = (units / f"elite-same-setup.{kind}").read_text()
            # ... and at rest until then, and always for the login screen's own user.
            self.assertIn("\nConditionPathExists=%S/elite/same-setup.json\nConditionUser=!@system\n", text)
            self.assertEqual("\nPartOf=graphical-session.target\n" in text, kind != "service")
        # What it runs, and that it can neither gain rights nor reach the network (`text` is the service).
        self.assertEqual(re.findall(r"^Exec\w+=(.*)$", text, re.M), ["/usr/bin/elite-app --same-setup"])
        self.assertIn("\nNoNewPrivileges=yes\nRestrictAddressFamilies=AF_UNIX\n", text)

    def test_the_registry_still_lists_all_ten_modules(self):
        reg = json.loads((self.dest / "usr/share/elite/registry.json").read_text())
        self.assertEqual(sorted(m["id"] for m in reg["modules"]), sorted(OWN + THIRD_PARTY))

    def test_the_override_covers_only_own_modules_schemas(self):
        text = (self.dest / "usr/share/glib-2.0/schemas/90_elite.gschema.override").read_text()
        sections = re.findall(r"^\[([^\]]+)\]$", text, re.M)
        self.assertTrue(sections)
        for s in sections:
            self.assertRegex(s, r"^org\.gnome\.shell\.extensions\.(spawn|trayicons|soundmix|clipperino)$")

    def test_the_override_compiles_against_the_own_modules_schemas_and_without_them(self):
        # With the schemas of the module packages (what a finished install has) ...
        with tempfile.TemporaryDirectory() as tmp:
            for xml in ("trayicons", "spawn", "soundmix"):
                for f in (ROOT / "vendor" / xml).rglob("*.gschema.xml"):
                    if "migration" not in f.parts and "cargo-vendor" not in f.parts:
                        shutil.copy(f, tmp)
            shutil.copy(self.dest / "usr/share/glib-2.0/schemas/90_elite.gschema.override", tmp)
            subprocess.run(["glib-compile-schemas", "--strict", "--dry-run", tmp], check=True)
        # ... and with none of them (the moment between unpacking Elite and its modules): no failure either.
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(self.dest / "usr/share/glib-2.0/schemas/90_elite.gschema.override", tmp)
            subprocess.run(["glib-compile-schemas", "--strict", "--dry-run", tmp], check=True)


class UndoingAModulesUpdate(unittest.TestCase):
    """The one step of Elite that runs as root: where it is, who may run it, and what it leaves behind."""

    HELPER = "/usr/libexec/elite-module-version"

    def test_the_program_polkit_and_the_code_name_the_same_file(self):
        code = (ROOT / "core/elite/moduleversion.py").read_text()
        self.assertIn(f'HELPER = "{self.HELPER}"\n', code)
        tree = (PKG / "install-tree.sh").read_text()
        self.assertIn(f'install -Dm755 packaging/elite-module-version "$dest{self.HELPER}"\n', tree)
        stub = (PKG / "elite-module-version").read_text().splitlines()
        self.assertEqual(stub[0], "#!/usr/bin/python3 -IB")          # nothing of the caller's reaches Python
        self.assertEqual([ln for ln in stub[1:] if ln and not ln.startswith("#")],
                         ["import sys", 'sys.path.insert(0, "/usr/share/elite/lib")',
                          "from elite.moduleversion import apart", "sys.exit(apart(sys.argv))"])

    def test_nobody_else_can_change_what_it_loads(self):
        # Built with a lax umask, the folders in the .deb were writable for everybody, __pycache__ among them.
        for script in ("install-tree.sh", "deb/build-deb.sh"):
            lines = [ln.split("#")[0].strip() for ln in (PKG / script).read_text().splitlines()]
            lines = [ln for ln in lines if ln]
            self.assertEqual(lines[:2], ["set -eu", "umask 022"], script)

    def test_polkit_asks_for_an_administrators_password_every_time(self):
        actions = list(ET.parse(PKG / "io.github.djshiye.Elite.policy").getroot().iter("action"))
        names = {m: json.loads((ROOT / f"modules/{m}/module.json").read_text())["name"] for m in OWN}
        self.assertEqual([a.get("id") for a in actions],
                         [f"io.github.djshiye.Elite.module-version.{m}" for m in sorted(names)])
        for action, module in zip(actions, sorted(names), strict=True):
            self.assertEqual({e.tag: e.text for e in action.find("defaults")},
                             {"allow_any": "no", "allow_inactive": "no", "allow_active": "auth_admin"})
            self.assertEqual({a.get("key").removeprefix("org.freedesktop.policykit.exec."): a.text
                              for a in action.iter("annotate")}, {"path": self.HELPER, "argv1": module})
            # The dialog names the module: any program of the person's could bring it up.
            self.assertEqual(action.findtext("message"),
                             f"Elite needs your password to change the version of {names[module]}")

    def test_the_packages_bring_what_asks_for_the_password(self):
        self.assertRegex((PKG / "elite.spec").read_text(), r"(?m)^Requires: +polkit$")
        self.assertIn("'polkit'", (PKG / "arch/PKGBUILD").read_text())
        depends = re.search(r"^Depends: (.*)$", (PKG / "deb/control.in").read_text(), re.M).group(1).split(", ")
        self.assertLessEqual({"pkexec", "polkitd"}, set(depends))

    def test_the_root_step_needs_nothing_but_pythons_own_library(self):
        # It must work while the desktop's packages are being changed, and import nothing a person could replace.
        out = subprocess.run([sys.executable, "-ISB", "-c", "import sys; sys.path.insert(0, sys.argv[1]); before = set("
                              "sys.modules); import elite.moduleversion; print(*(m for m in set(sys.modules) - before "
                              "if m.split('.')[0] not in sys.stdlib_module_names))", str(ROOT / "core")],
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(sorted(out), ["elite", "elite.moduleversion"])

    def test_removing_elite_on_ubuntu_ends_the_skipping(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs = Path(tmp) / "etc/apt/preferences.d"
            prefs.mkdir(parents=True)
            script = Path(tmp) / "postrm"
            script.write_text((PKG / "deb/postrm").read_text().replace("/etc/apt/", f"{tmp}/etc/apt/")
                              .replace("/var/lib/elite", f"{tmp}/var/lib/elite"))
            for how, left in (("upgrade", ["00-elite-skip.pref", "mine.pref"]), ("remove", ["mine.pref"]),
                              ("purge", ["mine.pref"])):
                for name in ("00-elite-skip.pref", "mine.pref"):
                    (prefs / name).write_text("Package: trayicons\n")
                subprocess.run(["sh", str(script), how], check=True, capture_output=True)
                self.assertEqual(sorted(p.name for p in prefs.iterdir()), left, how)

    def test_removing_elite_on_fedora_and_arch_ends_the_skipping(self):
        """The root step does it itself (`forget`), while it is still there; an update of Elite changes nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            helper, log = Path(tmp) / "helper", Path(tmp) / "log"
            helper.write_text(f'#!/bin/sh\necho "$*" >> {log}\nexit 1\n')      # never a reason to stop a removal
            helper.chmod(0o755)
            preun = re.search(r"^%preun\n(.*?)^%", (PKG / "elite.spec").read_text(), re.S | re.M).group(1)
            preun = preun.replace("%{_libexecdir}/elite-module-version", str(helper))
            install = (PKG / "arch/elite.install").read_text().replace(self.HELPER, str(helper))
            install = install.replace("/etc/pacman.conf", f"{tmp}/none").replace("/usr/share/elite/", f"{tmp}/none/")
            for argv, said in ((["sh", "-euc", preun, "preun", "1"], ""),
                               (["sh", "-euc", preun, "preun", "0"], "forget"),
                               (["bash", "-euc", install + "\npre_remove 0.5.0-1"], "forget"),
                               (["bash", "-euc", install + "\npost_upgrade 0.5.0-1 0.4.0-1"], "")):
                log.write_text("")
                with self.subTest(argv=argv[-1][-30:], first=argv[0]):
                    subprocess.run(argv, check=True, capture_output=True)
                    self.assertEqual(log.read_text().strip(), said)


class OverrideReadsOnlyOwnModules(unittest.TestCase):
    def test_a_third_party_defaults_file_is_left_out(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_override", PKG / "make-override.py")
        ovr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ovr)
        names = [p.parent.name for p in ovr.own_defaults(ROOT / "modules")]
        self.assertTrue(names)
        for n in names:
            self.assertIn(n, OWN)
        for n in THIRD_PARTY:
            self.assertNotIn(n, names)


class InstallShFreshInstall(unittest.TestCase):
    def setUp(self):
        self.script = (ROOT / "install.sh").read_text()

    def function(self, name: str) -> str:
        return re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", self.script, re.S | re.M).group(0)

    def test_module_repository_urls(self):
        want = {
            "fedora-glass": ("https://djshiye.github.io/fedora-glass/rpms", "https://djshiye.github.io/fedora-glass/apt",
                             "https://djshiye.github.io/fedora-glass/arch"),
            "trayicons": ("https://djshiye.github.io/trayicons/rpms", "https://djshiye.github.io/trayicons/apt",
                          "https://djshiye.github.io/trayicons/arch"),
            "soundmix": ("https://djshiye.github.io/SoundMix/rpms", "https://djshiye.github.io/SoundMix/apt",
                         "https://djshiye.github.io/SoundMix/arch"),
            "clipperino": ("https://djshiye.github.io/clipperino/rpm", "https://djshiye.github.io/clipperino/apt",
                           "https://djshiye.github.io/clipperino/arch"),
            "spawn": ("https://djshiye.github.io/spawn/rpms", "https://djshiye.github.io/spawn/apt",
                      "https://djshiye.github.io/spawn/arch"),
            "wheelguard": ("https://djshiye.github.io/wheelguard/rpms", "https://djshiye.github.io/wheelguard/apt",
                           "https://djshiye.github.io/wheelguard/arch"),
        }
        fn = self.function("module_url")
        for module, urls in want.items():
            for kind, url in zip(("rpm", "apt", "arch"), urls, strict=True):
                got = subprocess.run(["sh", "-c", f"{fn}\nmodule_url {module} {kind}"], capture_output=True,
                                     text=True, check=True).stdout.strip()
                self.assertEqual(got, url, f"{module} {kind}")

    def test_everglass_has_the_address_that_answers(self):
        """Its repository on GitHub is being renamed, and one of the two addresses answers."""
        text = "glass=fedora-glass\n" + self.function("find_glass") + self.function("module_url")
        for up, want in (("everglass", "everglass"), ("fedora-glass", "fedora-glass"), ("neither", "fedora-glass")):
            with self.subTest(up=up), tempfile.TemporaryDirectory() as tmp:
                curl = Path(tmp) / "curl"
                curl.write_text('#!/bin/sh\nfor a; do last="$a"; done\n'
                                f'case "$last" in */{up}/*) ;; *) exit 22 ;; esac\n')
                curl.chmod(0o755)
                script = f"{text}\nfind_glass\nmodule_url fedora-glass apt\nmodule_url spawn apt"
                out = subprocess.run(["sh", "-euc", script], capture_output=True, text=True, check=True,
                                     env={"PATH": f"{tmp}:{os.environ['PATH']}"}).stdout.split()
                self.assertEqual(out, [f"https://djshiye.github.io/{want}/apt", "https://djshiye.github.io/spawn/apt"])

    def test_the_checks_ask_for_everglasss_address_too(self):
        for script in ("packaging/ci-real-modules.sh", "tests/smoke/all-ten/run.sh", "tests/smoke/gnome-next/run.sh"):
            self.assertIn("packaging/everglass-site.sh", (ROOT / script).read_text(), script)

    def test_a_computer_that_missed_the_new_address_is_noticed(self):
        old, new = (f"https://djshiye.github.io/{n}/deb/" for n in ("fedora-glass", "everglass"))
        for family, folder, name, key in (("debian", "etc/apt/sources.list.d", "everglass.sources", "URIs: "),
                                          ("fedora", "etc/yum.repos.d", "fedora-glass.repo", "baseurl=")):
            for glass, text, left in (("everglass", key + old, True), ("fedora-glass", key + old, False),
                                      ("everglass", f"{key}{old}\n   {new}", False), ("everglass", key + new, False),
                                      ("everglass", f"{key}mirror+file:/usr/share/x", False),
                                      ("everglass", f"#{old}", False),
                                      ("everglass", f"{key}{old}\nEnabled: no", False), ("everglass", None, False)):
                with self.subTest(family=family, glass=glass, text=text), tempfile.TemporaryDirectory() as tmp:
                    (Path(tmp) / folder).mkdir(parents=True)
                    if text:
                        (Path(tmp) / folder / name).write_text(text + "\n")
                    fn = self.function("glass_left_behind").replace("/etc/", f"{tmp}/etc/")
                    script = f"family={family} glass={glass}\n{fn}\nif glass_left_behind; then echo yes; fi"
                    r = subprocess.run(["sh", "-euc", script], capture_output=True, text=True, check=True)
                    self.assertEqual(r.stdout, "yes\n" if left else "")

    def test_dnf_gets_each_repository_for_this_install_only_and_checked_with_the_key(self):
        for needle in ('"--repofrompath=$r,$(module_url "$m" rpm)/"', '"--setopt=$r.gpgcheck=1"',
                       '"--setopt=$r.repo_gpgcheck=1"', '"--setopt=$r.gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite"',
                       '"--setopt=$r.includepkgs=$names"'):
            self.assertIn(needle, self.script)

    def test_apt_gets_a_temporary_source_signed_by_elites_keyring_and_removes_it(self):
        self.assertIn("setup=/etc/apt/sources.list.d/elite-setup.sources", self.script)
        self.assertIn("Signed-By: /usr/share/keyrings/elite.asc", self.script)
        self.assertIn('trap \'sudo rm -f "$setup" "$setup_pin"; rm -rf "$work"\' EXIT', self.script)
        self.assertIn('module_url "$m" apt', self.script)

    def test_arch_gets_blocks_and_remove_takes_elite_and_the_modules(self):
        self.assertIn('add_pacman_block "$m" "$(module_url "$m" arch)"\n', self.script)
        self.assertIn('add_pacman_block "$m" https://djshiye.github.io/fedora-glass/arch', self.script)
        self.assertIn('for m in $PACKAGES; do drop_pacman_block "$m" "$(module_url "$(origin_of "$m")" arch)"; done',
                      self.script)
        for cmd in ("sudo dnf remove -y elite $mods", "sudo apt-get purge -y elite $mods",
                    "sudo pacman -R elite $mods"):
            self.assertIn(cmd, self.script)

    def test_from_source_installs_with_the_module_repositories_too(self):
        self.assertIn('install_elite "$pkg"', self.script)
        self.assertNotIn("cargo", self.script)   # Elite holds no compiled code any more

    def test_the_script_parses(self):
        subprocess.run(["sh", "-n", str(ROOT / "install.sh")], check=True)
        if shutil.which("dash"):
            subprocess.run(["dash", "-n", str(ROOT / "install.sh")], check=True)


class Version(unittest.TestCase):
    def test_every_place_says_the_same_version(self):
        v = (ROOT / "VERSION").read_text().strip()
        self.assertIn(f'__version__ = "{v}"', (ROOT / "app/elite_app/__init__.py").read_text())
        self.assertIn(f'<release version="{v}"', (ROOT / "app/data/io.github.djshiye.Elite.metainfo.xml").read_text())
        self.assertIn(f"- {v}-1\n", (PKG / "elite.spec").read_text())


if __name__ == "__main__":
    unittest.main()
