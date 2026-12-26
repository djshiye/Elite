# How updates reach people

Since Elite 0.2.0, Elite is a harness. Installing it installs every module as a package of its
own, from that module's own signed repository, under the module's own name. An update to any
module reaches people through a normal `dnf upgrade`, `apt upgrade` or `pacman -Syu`, and
through **Check for updates** in the Elite app, with no new Elite release. Elite's own version
changes only for Elite's own features.

## What comes from where

| Module | Package | Comes from | Updates when |
|---|---|---|---|
| Everglass (Fedora Glass before its 2.0.0) | `everglass` | djshiye.github.io/fedora-glass, soon djshiye.github.io/everglass | Dino publishes an Everglass release |
| Tray Icons | `trayicons` | djshiye.github.io/trayicons | a Tray Icons release |
| SoundMix | `soundmix` | djshiye.github.io/SoundMix | a SoundMix release |
| Clipperino | `clipperino` | djshiye.github.io/clipperino | a Clipperino release |
| Spawn | `spawn` | djshiye.github.io/spawn | a Spawn release |
| Wheelguard | `wheelguard` | djshiye.github.io/wheelguard | a Wheelguard release |
| Everbar | `everbar` | djshiye.github.io/Everbar | an Everbar release |

`elite` depends on the seven packages by name. (It asks for Everglass by its first name, `fedora-glass`, which its
package still answers to: on Ubuntu and Arch through a small second package that only brings `everglass`.) Each module package brings its own repository
file (`/etc/yum.repos.d/<name>.repo`, an apt source and pin, or a pacman block) and its own
copy of the signing key. Every repository is signed with the same key as Elite
(fingerprint `D49A 3081 6825 7FDB F9D5  AE14 BD1A C1C6 F56A 7252`). Each repository lets only
its own package through: dnf with `includepkgs`, apt with a pin on the repository's origin.

## From a module release to `dnf upgrade`

1. Dino tags a release in the module's repository (for example `v2.1.1` in clipperino).
2. That repository's release workflow builds the rpm, deb and Arch packages and makes a **draft**
   release with build attestations. No key is involved. About 10 to 20 minutes. Before the draft is made,
   all seven modules start together with the new package (below).
3. On Dino's PC, the module's signer timer (`<module>-sign enable-auto`) looks for new drafts
   every 10 minutes. It checks the draft, signs the packages and the repository indexes, and
   uploads the signed repository. The release goes public at that moment.
4. The module's Pages workflow checks every signature again, refuses anything older than what is
   already published, and publishes. A few minutes.
5. On people's computers, the repository index is at most an hour old (`metadata_expire=1h`), so
   a plain `dnf upgrade` sees the release within the hour; `dnf upgrade --refresh` and Elite's
   **Check for updates** fetch a fresh index at once.

So a tagged release is offered by `dnf upgrade --refresh` about 20 to 40 minutes after the tag,
as long as Dino's PC is on and he is logged in. If it is off, the release is signed a few minutes
after his next login.

## Signing without anyone at the keyboard

The private key never goes on GitHub, in any repository. It stays on Dino's PC, and only the
signer there uses it. Running unattended means one trade-off: the key has to be unlockable
without typing its password each time. The first time the signer asks for the password, tick
**Save in password manager**. From then on GNOME's keyring unlocks the key whenever Dino is
logged in, and the keyring itself is locked while he is logged out.

What this protects against, and what it doesn't:

- Nobody who can reach GitHub, the releases or the website can sign anything.
- Every package is built by GitHub from a tagged commit, with attestations; the signer checks
  the draft before it signs.
- Anyone who can run programs as Dino while he is logged in can use the key, as they could with
  any saved password. Keep the PC's own login strong and the disk encrypted.

Lost key, backups and moving to a new key: see [SIGNING.md](SIGNING.md).

## What people see before and after an update

- **What's new** in the app shows the release notes of each module, from its own project page. A release
  without notes of its own shows the titles of the changes in it, so write those for people to read.
- **Restore points**: Elite keeps every setting right before Update now installs. An update that came
  another way (`dnf`, `apt`, `pacman`, GNOME) is noticed at the next login, before GNOME Shell loads the new
  version, and the settings are kept then. Going back to one changes settings and on or off, never versions.
- **Undo an update**: when a module's new release is bad, people go back to the one before it, on the Updates
  page or with `elite undo` ([ARCHITECTURE.md](ARCHITECTURE.md), section 8). The bad release is skipped on their
  computers until a newer one is out, so the way to mend a bad release is another one with a higher version. Keep
  the last three releases in each module's repository (the signers do), or there is nothing to go back to.

## All modules together

`.github/workflows/all-ten.yml` installs Elite and all seven modules on Fedora, Ubuntu and Arch the way people get
them, logs in to a real GNOME Shell, opens an app, the overview and every panel menu, and fails when a module is
off or gives an error ([tests/smoke/all-ten](../tests/smoke/all-ten/README.md)).

- **Before each release of a module.** (Everbar's workflow doesn't call it yet.) The module's release workflow builds its packages, then runs
  this check with the new package put over the published one. No draft release is made, so nothing is signed and
  nobody gets it, unless the new package works and the others still do.
- **Every day,** because the systems change too. GitHub sends an email about a failed run.

(The check keeps the name it had when there were ten modules, because their release workflows call it by that name.)

## The next GNOME

[GNOME-VERSIONS.md](GNOME-VERSIONS.md) says what people can count on when GNOME changes, and has the calendar and
the steps for GNOME 52. Every Monday, `.github/workflows/gnome-next.yml` uses the seven modules on Fedora Rawhide,
which has each new GNOME months before it is out. Until then it says there is nothing newer to test. After that it
fails, and GitHub emails about it, when a module breaks or doesn't say in time that it supports the new GNOME. To
run it by hand: `tests/smoke/gnome-next/run.sh --now` in a disposable Rawhide container.

## Moving to Everbar

Everbar took over from Dash to Panel, Just Perfection, Deja Window and Extension List, in the two steps that 0.2.0 took:

- **Elite 0.9.4** adds Everbar's repository (`elite-modules.repo`, an apt source, or a pacman block), and nothing else.
- **The Elite after it** depends on `everbar` and takes those files away again, because Everbar brings its own. At the next
  login, before GNOME Shell starts, `elite takeover --login` turns the four off and Everbar on
  ([ARCHITECTURE.md](ARCHITECTURE.md), section 5).

A computer that missed 0.9.4: dnf installs it first and the next Elite after that; apt keeps the old Elite, and
`pacman -Syu` stops with `cannot resolve "everbar"`. Running `install.sh` once moves it. So the second step is published only
after Everbar is live and 0.9.4 has been out for some days.

Rehearsed on Fedora 45, Ubuntu 26.10 and Arch (2026-12-26) with signed stand-in repositories: 0.9.3, 0.9.4 and the next one
by plain system updates, a computer that missed 0.9.4, new installs, and removing. `tests/smoke/upgrade-login` logs in to a real
GNOME before and after, as people with every mix of on, off and their own settings.

## Moving from Elite 0.1 to 0.2

Tested on Fedora 45 and Ubuntu 26.10 (2026-12-19): Elite 0.1.5 installed from the live
repository, then 0.1.6 and 0.2.0 with the six module packages built from their own
repositories. After the upgrade every module's files belong to its own package, nothing
is left owned by `elite`, the bridge repository file is gone, each module's own repository
is in place, every file verifies, and a later module release is offered with Elite unchanged.

Arch tested the same way on 2026-12-21: Elite 0.1.5 (the signed release package), then 0.1.6
from the live signed repository, then 0.2.0 by a plain `pacman -Syu`, with the six modules
coming from their real signed repositories at djshiye.github.io. All 29 checks pass.

Elite 0.1.0 to 0.2.1 never ran `elite setup` at login: its autostart entry named a phase, and
GNOME skips such entries. People who upgraded to 0.2.0 or 0.2.1 lost the four third-party
extensions. Elite 0.2.2 runs it, and first puts back any copy of the four that Elite 0.1 had moved
to its backup folder, before GNOME Shell starts, with no download and no question.

Elite 0.1 shipped every module inside the `elite` package. The move takes two steps, so it
works with a plain upgrade:

- **Elite 0.1.6** adds the six module repositories (`elite-modules.repo`, an apt source, or
  pacman blocks), so the package manager can see the module packages.
- **Elite 0.2.0** depends on the six packages. In the same transaction, each module package
  takes over its files from the old `elite` package (`Replaces`/`Breaks elite (<< 0.2.0~)` on
  Ubuntu, the rpm's own file hand-over on Fedora), Elite 0.2.0 removes the 0.1.6 bridge
  repository file, and the four third-party extensions leave the system folder. At the next
  login `elite setup` puts them back from extensions.gnome.org, with the person's settings and
  on/off choices kept.

On Ubuntu, `sudo apt upgrade` and the Software Updater install 0.2.0 with its new module
packages; the older `apt-get upgrade` holds Elite back, because it never installs new packages
(`sudo apt-get dist-upgrade` or `sudo apt install elite` then does it).

On Fedora, a computer that skipped 0.1.6 gets 0.1.6 first (dnf picks the newest version it can
install), then 0.2.0 at the next upgrade. apt and pacman don't step through versions: an Ubuntu
or Arch computer that never upgraded while 0.1.6 was the newest keeps its old Elite and is told
nothing is wrong. Running `install.sh` once moves it to 0.2.0. So 0.2.0 is published only after
0.1.6 has been out for a while.
