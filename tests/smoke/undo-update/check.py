# SPDX-License-Identifier: Apache-2.0
"""What run.sh checks, on Fedora, Ubuntu and Arch. Runs as root; the person is the account named as its argument.

A module gets its newest release from an earlier one, as an update does. Then the person goes back with `elite undo`:
  * without permission nothing happens; with it, the version before is there within seconds;
  * the system's own updates, and the ones GNOME's software app and Elite's Updates page look for, leave the bad
    version out, and nothing else on the system changed, the person's own rules for updates included;
  * `elite undo --newest` brings it back, and leaves no trace of having skipped it;
  * a release after the bad one comes with the system's next update by itself;
  * where the package manager ends with an error although it is done, it is done;
  * the step that runs as root does nothing but that, whatever it is asked;
  * taking Elite away takes away what it told the package manager.
What the versions are is asked of the package manager and the modules' sites, never of Elite."""

import json
import os
import pwd
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

USER = sys.argv[1]
HELPER = "/usr/libexec/elite-module-version"
RULES = Path("/etc/polkit-1/rules.d/00-elite-undo-test.rules")
NEXT = Path("/var/tmp/elite-undo-next")             # a stand-in for the site, with a release after the newest one
SITES = {"soundmix": "SoundMix", "everbar": "Everbar"}
# (The first ones with an earlier version are used. Not fedora-glass: its package is called everglass from 2.0.0 on, and
# Elite doesn't go back past that.)
MODULES = ("trayicons", "spawn", "soundmix", "clipperino", "wheelguard", "everbar")
NAMES = {"trayicons": "Tray Icons", "spawn": "Spawn", "soundmix": "SoundMix",
         "clipperino": "Clipperino", "wheelguard": "Wheelguard", "everbar": "Everbar"}
failures = []


def sh(*argv, must=True) -> str:
    """What a program prints. It has to work, unless must is False."""
    env = {**os.environ, "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"}
    r = subprocess.run([str(a) for a in argv], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, errors="replace", check=False, env=env)
    if must and r.returncode != 0:
        raise SystemExit(f"{' '.join(map(str, argv))} failed ({r.returncode}):\n{r.stdout[-3000:]}")
    return r.stdout


def elite(*args):
    """The command as the person runs it: (exit status, what it said, seconds)."""
    who, at = pwd.getpwnam(USER), time.monotonic()
    r = subprocess.run(["/usr/bin/elite", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
                       user=who.pw_uid, group=who.pw_gid, extra_groups=[], cwd=who.pw_dir,
                       env={"HOME": who.pw_dir, "USER": USER, "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    return r.returncode, r.stdout.strip() or r.stderr.strip(), time.monotonic() - at


def undoable(module):
    code, out, _ = elite("undo", "--json")
    assert code == 0, out
    return next(u for u in json.loads(out) if u["id"] == module)


def check(name, ok, seen=""):
    print(f"  {'ok' if ok else 'FAILED'}  {name}" + (f"   (saw: {seen})" if not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def allow(yes):
    """The person's password, given or not: a rule for these actions, in place of typing it."""
    if yes:
        RULES.parent.mkdir(parents=True, exist_ok=True)
        RULES.write_text('polkit.addRule(function(action, subject) {\n'
                         '    if (action.id.indexOf("io.github.djshiye.Elite.module-version.") == 0 &&\n'
                         f'        subject.user == "{USER}") return polkit.Result.YES;\n'
                         '});\n')
    else:
        RULES.unlink(missing_ok=True)
    time.sleep(1.5)                                  # polkitd watches the folder


def published(pm, module):
    """The releases of a module that Elite's package takes, oldest first."""
    oldest = json.loads(sh("/usr/bin/python3", "-I", "-c", "import json, sys; "
                           "sys.path.insert(0, '/usr/share/elite/lib'); "
                           "from elite.moduleversion import MINIMUM; print(json.dumps(MINIMUM))"))[module]
    return sorted((v for v in set(pm.published(module)) if number(v) >= number(oldest)), key=number)


def number(version):
    return tuple(int(n) for n in re.findall(r"\d+", version.split("-")[0]))


def upstream(version):
    return version.split("-")[0]


class Fedora:
    def installed(self, module):
        return sh("rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}", module)

    def published(self, module):
        return sh("dnf", "-q", f"--repo={module}", "repoquery", "--available", "--qf", "%{version}-%{release}\n",
                  module).split()

    def older(self, module, version):
        sh("dnf", "-y", f"--repo={module}", "downgrade", f"{module}-{version}")

    def update(self, module):
        sh("dnf", "-y", f"--repo={module}", "upgrade", module)

    def all_packages(self):
        return sorted(sh("rpm", "-qa").split())

    def system_update_brings(self, module):
        """What `dnf upgrade` would do to the module, "" when it would leave it."""
        out = sh("dnf", "upgrade", "--assumeno", "--disablerepo=elite", module, must=False)
        found = re.search(rf"^ {module} +\S+ +(\S+) +\S+", out, re.M)
        return found.group(1).split(":")[-1] if found else ""

    RULES = Path("/etc/dnf/versionlock.toml")
    OWN_RULE = ('# mine\nversion = "1.0"\n\n[[packages]]\nname = "kernel"\ncomment = "until the driver works"\n'
                '[[packages.conditions]]\nkey = "evr"\ncomparator = "<"\nvalue = "9.0"\n')

    def traces(self, module):
        return [ln for ln in (self.RULES.read_text() if self.RULES.exists() else "").splitlines() if module in ln]

    def publish(self, module, version, release="1"):
        spec, repo = NEXT / "next.spec", f"/etc/yum.repos.d/{module}.repo"
        # It brings its repository's file, as every module's package does. Its own removal script fails, as one of a
        # bad update can: dnf then ends with an error, and has done it all.
        # It is for the same kind of processor as the module's own: dnf refuses to go back from one kind to another
        # (Spawn's package is for any, SoundMix's is not).
        arch = sh("rpm", "-q", "--qf", "%{ARCH}", module)
        spec.write_text("%global debug_package %{nil}\n"
                        f"Name: {module}\nVersion: {version}\nRelease: {release}\nSummary: x\nLicense: MIT\n"
                        f"BuildArch: {arch}\n%description\nx\n%install\ninstall -Dm644 {repo} %{{buildroot}}{repo}\n"
                        f"%postun\nexit 1\n%files\n%config {repo}\n")
        sh("rpmbuild", "-bb", "--define", f"_topdir {NEXT}/build", "--define", f"_rpmdir {NEXT}/repo", spec)
        sh("createrepo_c", "-q", NEXT / "repo")
        Path("/etc/yum.repos.d/zz-next.repo").write_text(
            f"[zz-next]\nname=next\nbaseurl=file://{NEXT}/repo\nenabled=1\ngpgcheck=0\nrepo_gpgcheck=0\n"
            "metadata_expire=0\n")          # never an old list: releases come within a second here

    def publish_next(self, module):
        self.publish(module, "99.0")

    def system_update(self, module):
        sh("dnf", "-y", "--disablerepo=elite", "upgrade", module)

    def remove_elite(self):
        sh("dnf", "-y", "remove", "elite")


class Ubuntu:
    def installed(self, module):
        return sh("dpkg-query", "-W", "-f=${Version}", module)

    def published(self, module):
        rows = [ln.split("|") for ln in sh("apt-cache", "madison", module).splitlines()]
        return [r[1].strip() for r in rows if "djshiye.github.io" in r[2]]

    def _get(self, *args):
        sh("apt-get", "-y", "-q", "--no-install-recommends", *args)

    def older(self, module, version):
        self._get("--allow-downgrades", "install", f"{module}={version}")

    def update(self, module):
        self._get("--only-upgrade", "install", module)

    def all_packages(self):
        return sorted(sh("dpkg-query", "-W", "-f=${Package}-${Version}\n").split())

    def system_update_brings(self, module):
        out = "".join(sh("apt-get", "-s", how) for how in ("upgrade", "dist-upgrade"))
        found = re.search(rf"^Inst {module} (?:\[\S+\] )?\((\S+)", out, re.M)
        return found.group(1) if found else ""

    RULES = Path("/etc/apt/preferences")
    OWN_RULE = "# mine\nPackage: linux-image-generic\nPin: version 7.0*\nPin-Priority: 990\n"

    def traces(self, module):
        return [str(p) for p in Path("/etc/apt/preferences.d").glob("*elite*") if module in p.read_text()]

    def half_installed(self, there):
        """Another package of the system whose script fails: apt then ends whatever it does with an error."""
        if not there:
            sh("dpkg", "--purge", "--force-all", "elite-undo-broken")
            return
        root = NEXT / "broken"
        (root / "DEBIAN").mkdir(parents=True)
        (root / "DEBIAN/control").write_text("Package: elite-undo-broken\nVersion: 1\nArchitecture: all\n"
                                             "Maintainer: x <x@localhost>\nDescription: x\n")
        (root / "DEBIAN/postinst").write_text("#!/bin/sh\nexit 1\n")
        (root / "DEBIAN/postinst").chmod(0o755)
        sh("dpkg-deb", "-b", root, NEXT / "broken.deb")
        sh("dpkg", "-i", NEXT / "broken.deb", must=False)

    def publish_next(self, module):
        root = NEXT / "root"
        (root / "DEBIAN").mkdir(parents=True)
        control = (f"Package: {module}\nVersion: 99.0-1\nArchitecture: all\nMaintainer: x <x@localhost>\n"
                   "Description: x\n")
        (root / "DEBIAN/control").write_text(control)
        deb = NEXT / f"{module}_99.0-1_all.deb"
        sh("dpkg-deb", "-b", root, deb)
        (NEXT / "Packages").write_text(f"{control}Filename: ./{deb.name}\nSize: {deb.stat().st_size}\n"
                                       f"SHA256: {sh('sha256sum', deb).split()[0]}\n")
        sh("chmod", "-R", "a+rX", NEXT)
        Path("/etc/apt/sources.list.d/zz-next.list").write_text(f"deb [trusted=yes] file:{NEXT} ./\n")
        sh("apt-get", "update", "-qq", "-o", "Dir::Etc::sourcelist=/etc/apt/sources.list.d/zz-next.list",
           "-o", "Dir::Etc::sourceparts=/dev/null", "-o", "APT::Get::List-Cleanup=0")

    def system_update(self, module):
        self._get("--only-upgrade", "install", module)

    def remove_elite(self):
        self._get("remove", "elite")


class Arch:
    def installed(self, module):
        return sh("pacman", "-Q", module).split()[1]

    def published(self, module):
        """pacman's index has only the newest. The one for Ubuntu on the same site names them all."""
        index = f"https://djshiye.github.io/{SITES.get(module, module)}/apt/Packages"
        with urllib.request.urlopen(index, timeout=60) as r:
            return re.findall(r"^Version: (\d[\d.]*-\d+)", r.read().decode(), re.M)

    def older(self, module, version):
        site = sh("pacman-conf", f"--repo={module}", "Server").split()[0]
        newest, file = sh("pacman", "-Sddp", "--print-format", "%v %f", module).split()[-2:]
        sh("pacman", "-U", "--noconfirm", f"{site}/{file.replace(newest, version)}")

    def update(self, module):
        sh("pacman", "-S", "--noconfirm", module)

    def all_packages(self):
        return sorted(sh("pacman", "-Q").replace(" ", "-").split())

    def system_update_brings(self, module):
        out = sh("pacman", "-Sup", "--print-format", "%n %v", must=False)
        found = re.search(rf"^{module} (\S+)$", out, re.M)
        return found.group(1) if found else ""

    RULES = Path("/etc/pacman.conf")
    OWN_RULE = ""                                    # what is in there already

    def traces(self, module):
        hooks = Path("/etc/pacman.d/hooks")
        lines = [ln for ln in Path("/etc/pacman.conf").read_text().splitlines()
                 if re.match(rf"IgnorePkg.*{module}|.*Elite: skips", ln)]
        return lines + [p.name for p in (hooks.iterdir() if hooks.is_dir() else ()) if "elite" in p.name]

    def publish_next(self, module):
        # pacman runs its hooks only when it changes something: there is another package to update as well.
        for name, version in ((module, "99.0-1"), ("elite-undo-other", "1-1")):
            root, file = NEXT / name, NEXT / f"{name}-{version}-any.pkg.tar.xz"
            root.mkdir()
            (root / ".PKGINFO").write_text(f"pkgname = {name}\npkgbase = {name}\npkgver = {version}\npkgdesc = x\n"
                                           "url = x\nbuilddate = 1\npackager = x\nsize = 0\narch = any\n")
            sh("bsdtar", "-cJf", file, "-C", root, ".PKGINFO")
            sh("repo-add", "-q", NEXT / f"{module}.db.tar.gz", file)
        conf = Path("/etc/pacman.conf")
        self.site = conf.read_text()
        text, n = re.subn(rf"^\[{module}\]\n(?:[^\[\n].*\n)+", f"[{module}]\nSigLevel = Never\nServer = file://{NEXT}\n",
                          conf.read_text(), flags=re.M)
        assert n == 1, text
        conf.write_text(text)
        sh("chmod", "-R", "a+rX", NEXT)
        Path(f"/var/lib/pacman/sync/{module}.db").unlink(missing_ok=True)

    def system_update(self, module):
        sh("pacman", "-Sy")
        self.first = self.system_update_brings(module)
        sh("pacman", "-S", "--noconfirm", "elite-undo-other")       # any change ends the skip once 99.0 is known
        self.then = self.system_update_brings(module)
        sh("pacman", "-S", "--noconfirm", "--needed", module)

    def site_back(self, module):
        """The module's own repository again, in place of the stand-in."""
        Path("/etc/pacman.conf").write_text(self.site)
        Path(f"/var/lib/pacman/sync/{module}.db").unlink(missing_ok=True)
        sh("pacman", "-Sy")

    def remove_elite(self):
        sh("pacman", "-R", "--noconfirm", "elite")


def updates_page_offers(module):
    """The version Elite's Updates page would show for the module, "" for none. It asks PackageKit, as GNOME's software
    app does (on Arch checkupdates)."""
    code, out, _ = elite("update", "--check", "--json")
    assert code == 0, out
    return next((m["available"] for m in json.loads(out).get("modules") or [] if m["id"] == module), "")


def settled(ask, expected, at_least=0.0, at_most=45.0):
    """The answer once it is the expected one. PackageKit needs a few seconds to notice what was done without it, so
    an answer that is right at once counts only when it still is after at_least seconds."""
    start = time.monotonic()
    while True:
        answer = ask()
        waited = time.monotonic() - start
        if (answer == expected and waited >= at_least) or waited > at_most:
            return answer
        time.sleep(1)


def undone_at_once(pm, module, before, bad):
    """Fedora: an update undone within seconds. PackageKit has just read everything anew, from before the update, and
    ignores for five seconds what dnf tells it: about the update, and about the undoing. Left alone, it would offer
    the bad version for as long as it runs."""
    pm.older(module, before)
    elite("undo")
    sh("pkcon", "-p", "refresh", "force")
    first = updates_page_offers(module)
    pm.update(module)
    code, said, _ = elite("undo", module)
    assert code == 0 and pm.installed(module) == before, said
    brings = settled(lambda: updates_page_offers(module), "", at_least=12, at_most=20)
    check("an update undone within seconds isn't offered again either", (first, brings) == (upstream(bad), ""),
          (first, brings))
    code, said, _ = elite("undo", "--newest", module)
    assert code == 0 and pm.installed(module) == bad, said


def refuses(pm, module, installed, older):
    """What only the root step can refuse: this is the same step without the password."""
    def ask(*args):
        r = subprocess.run([HELPER, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
        answer = json.loads(r.stdout)
        return answer["code"] if r.returncode == 1 and answer["ok"] is False else "did it"
    before = pm.all_packages(), pm.traces(module)
    odd = [("bash", "back", "5.3-1", "5.2-1"), ("bash", "newest"), ("elite", "back", "1.0-1", "0.9-1"), ("--help",), (),
           (module,), (module, "remove"), (module, "back"), (module, "back", installed), (module, "newest", "--force"),
           (module, "back", installed, "--force"), (module, "back", installed, "https://example.org/x-1-1.rpm"),
           (module, "back", installed, "/tmp/x-1-1.rpm"), (module, "back", installed, f"{older} bash"),
           (module, "back", installed, installed), (module, "back", installed, "99.9-1"),
           ("back", module, older), ("newest", module), ("tidy", module), ("forget", module)]
    said = {args: ask(*args) for args in odd}
    check(f"{len(odd)} odd calls of the root step are refused", set(said.values()) == {"refused"}, said)
    said = ask(module, "back", older, "0.0.1-1"), ask(module, "back", installed, "0.0.1-1")
    check("and so are a version that isn't installed any more, and one that never was", said == ("changed", "missing"),
          said)
    check("and nothing changed", (pm.all_packages(), pm.traces(module)) == before)


def main():
    os_release = dict(ln.split("=", 1) for ln in Path("/etc/os-release").read_text().splitlines() if "=" in ln)
    ids = f"{os_release['ID']} {os_release.get('ID_LIKE', '')}".replace('"', "").split()
    pm = Fedora() if "fedora" in ids else Arch() if "arch" in ids else Ubuntu()
    os.umask(0o022)
    sh("rm", "-rf", NEXT)
    NEXT.mkdir(parents=True)
    RULES.unlink(missing_ok=True)
    if pm.OWN_RULE:
        pm.RULES.write_text(pm.OWN_RULE)
    own_rules = pm.RULES.read_text()

    module, versions = next((m, v) for m in MODULES if len(v := published(pm, m)) > 1)
    before, bad, name = versions[-2], versions[-1], NAMES[module]
    print(f"== {type(pm).__name__}: {name} {before}, updated to {bad}", flush=True)
    if pm.installed(module) != before:
        pm.older(module, before)
    elite("undo")                                    # Elite sees the version there is, as it does at every login
    if isinstance(pm, Fedora):
        sh("pkcon", "-p", "refresh", "force")        # as GNOME does every day. The test's account may not: nobody is
                                                     # logged in here
    # While nothing is skipped both offer the newest one: else that they don't, later on, would say nothing.
    offered = (pm.system_update_brings(module), settled(lambda: updates_page_offers(module), upstream(bad)))
    check("the update is offered, by the system and by Elite", offered == (bad, upstream(bad)), offered)
    pm.update(module)
    assert pm.installed(module) == bad, pm.installed(module)
    packages = pm.all_packages()
    u = undoable(module)
    check("Elite saw the update and offers the version before", u["recent"] and not u["skipping"]
          and u["updated_from"] == u["back_to"] == upstream(before), u)

    code, said, _ = elite("undo", module)
    check("without permission it says so and changes nothing",
          code != 0 and said and pm.installed(module) == bad and not pm.traces(module), (code, said, pm.traces(module)))
    refuses(pm, module, bad, before)
    allow(True)
    code, said, took = elite("undo", module)
    now = pm.installed(module)
    check(f"the version before is back, in {took:.1f} s", code == 0 and now == before, (code, said, now))
    check("and it says so", said == f"{name} is back to {upstream(before)}. Log out and back in to finish.", said)
    others = [{p for p in ps if not p.startswith(f"{module}-")} for ps in (packages, pm.all_packages())]
    check("nothing else changed on the system", others[0] == others[1], others[0] ^ others[1])
    brings = pm.system_update_brings(module)
    check("the system's updates leave the bad version out", brings == "", brings)
    brings = settled(lambda: updates_page_offers(module), "", at_least=12 if isinstance(pm, Fedora) else 0, at_most=20)
    check("and so do GNOME's and Elite's own", brings == "", brings)
    u = undoable(module)
    check("Elite knows what is skipped", (u["skipping"], u["skips"], u["recent"]) == (True, upstream(bad), False), u)

    code, said, took = elite("undo", "--newest", module)
    now = pm.installed(module)
    check(f"the newest one is back, in {took:.1f} s", code == 0 and now == bad, (code, said, now))
    check("and nothing is skipped any more", pm.traces(module) == [], pm.traces(module))
    check("the person's own rules are as they were", pm.RULES.read_text() == own_rules, pm.RULES.read_text())

    if isinstance(pm, Fedora):
        undone_at_once(pm, module, before, bad)
    code, said, _ = elite("undo", module)
    assert code == 0 and pm.installed(module) == before, said
    if isinstance(pm, Fedora):
        pm.publish(module, upstream(bad), "1.fc99")
        brings = pm.system_update_brings(module)
        check("the bad release built again for the next Fedora is left out too", brings == "", brings)
    pm.publish_next(module)
    pm.system_update(module)
    now = pm.installed(module)
    check("a release after the bad one comes with the system's update", upstream(now) == "99.0", now)
    if isinstance(pm, Arch):
        check("(pacman skips by name: Elite ends that by itself, with the first update of anything)",
              (pm.first, pm.then, pm.traces(module)) == ("", "99.0-1", []), (pm.first, pm.then, pm.traces(module)))
    else:
        # And that one is bad as well. On Ubuntu another package is broken, on Fedora its own removal script is.
        if isinstance(pm, Ubuntu):
            pm.half_installed(True)
        code, said, _ = elite("undo", module)
        now, brings = pm.installed(module), pm.system_update_brings(module)
        # To the version that was here before 99.0, not to the one that was turned down.
        check("an error of the package manager doesn't hide that it is done",
              (code, now, brings) == (0, before, "") and f"back to {upstream(before)}" in said,
              (code, said, now, brings))
        if isinstance(pm, Ubuntu):
            pm.half_installed(False)

    # Elite gone while something is skipped.
    other = next((m for m in MODULES if m != module and len(published(pm, m)) > 1), None)
    if not other and isinstance(pm, Arch):           # nothing is skipped any more: the same one once more
        pm.site_back(module)
        other = module
    if other:
        newest = published(pm, other)
        pm.older(other, newest[-2])
        elite("undo")
        pm.update(other)
        code, said, _ = elite("undo", other)
        check(f"{NAMES[other]} went back as well", code == 0 and pm.traces(other) != [], (code, said))
    check("something is skipped as Elite goes", pm.traces(other or module) != [])
    pm.remove_elite()
    left = pm.traces(module) + (pm.traces(other) if other else [])
    check("taking Elite away takes that away too", left == [], left)
    if not isinstance(pm, Arch):                     # (its file names the stand-in's repository by now)
        check("and leaves the person's own rules", pm.RULES.read_text() == own_rules, pm.RULES.read_text())
    allow(False)
    print("all fine" if not failures else f"{len(failures)} failed: {'; '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
