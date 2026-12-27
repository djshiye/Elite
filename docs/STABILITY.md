# What stays the same through Elite 1.x

Elite 1.0 comes with a promise: until a 2.0, an update never breaks what you or your scripts rely on. This page
says what that covers. Each point marked ✓ is held by an automatic test. They run before a release, but for the one
that runs the installer itself and takes an address down: that one runs every day, and whenever the installer changes.

## For everyone

- **Any older Elite updates to any newer one**, 0.1 included, with nothing lost: your settings, what you turned
  on or off, and what every extension did for you. ✓ If your system doesn't offer the update, run
  [`install.sh`](INSTALL.md#the-quick-way) again. That is safe at any time.
- **An update never changes a setting you chose**, and never turns on something you turned off. ✓ A new version may
  come with a better default. You get that only where you never changed that setting.
- **You can leave, and come back.** Removing Elite takes its own extensions with it, turns what they replaced back
  on, and keeps your settings. (The extensions you switched to Everbar from are gone for good: extensions.gnome.org has
  them.) Installing it again brings your desktop back as you had it. ✓
- **You can go back** to the version before, and Elite still reads what the newer one saved. ✓
- **A saved setup loads in every 1.x**, and computers with different 1.x versions can share one setup. A setting that
  only the newer Elite knows is left alone on the older one, and Elite tells you.
- **The seven extensions stay.** If one is ever replaced by another, as Everbar replaces four, Elite
  asks first, and your settings and what you had on or off move along. ✓ If one can't go on, Elite says so in the app and in
  the changelog first, and your desktop keeps working without it.
- **One of Elite's addresses being down never stops your system's updates** on Fedora and Arch. ✓ On Ubuntu, `apt
  update` shows an error for that address, and the rest still updates.

## For scripts

- **The `elite` command.** Commands and options keep their names and what they do. New ones may come. ✓
- **`--json` output.** Fields keep their name, type and meaning. New ones may come, so ignore those you don't know. ✓
- **Exit codes.** `0` is fine, `1` is a failure or something that needs attention, `2` is a wrong command. ✓
- The **text** meant for people may change at any time. Use `--json` in scripts.
- `install.sh` keeps `--from-source` and `--remove`, and running it with nothing installs or updates.

## For packages and mirrors

- **Names.** The package is `elite`. It needs `fedora-glass`, `trayicons`, `soundmix`, `clipperino`, `spawn`,
  `wheelguard` and `everbar`.
- **Addresses.** `https://djshiye.github.io/Elite/` keeps `rpms/` (Fedora), `apt/gnome<number>/` (Ubuntu) and `arch/`.
- **The signing key** changes only as [Signing](SIGNING.md) says, never silently.
- **Module versions.** Each Elite package names the oldest version of each module that it works with, never a
  newest one. So a module can always update without a new Elite, and an old module can't be left beside an Elite
  that needs more. The oldest version goes up only when Elite really uses something newer. ✓

## Which systems

Elite supports the newest GNOME: today that is GNOME 51, on Fedora 45, Ubuntu 26.10 and Arch. When a new GNOME comes,
a 1.x version adds it ([when, on each system](GNOME-VERSIONS.md)). When your system's GNOME is no longer supported, nothing is taken away: you keep the last Elite
made for it, and it goes on working, without new versions. This isn't counted as a breaking change.

## Not covered

- The Python code inside Elite (`elite`, `elite_app`), its D-Bus names and the layout of `/usr/share/elite`. They are
  Elite's own, and change as needed.
- Settings inside an extension that its author removes or renames.
- Where things are in the app, and how they look.

## The numbers

`MAJOR.MINOR.PATCH`: **PATCH** repairs, **MINOR** adds, and **MAJOR** is the only one that may break this promise.

## For people who change Elite

What the promise means in the code. A change to one of these files that breaks it needs a 2.0.

| What | Rule through 1.x | Where |
| --- | --- | --- |
| `~/.local/state/elite/state.json` | `state_version` stays `1`. Keys are only added, and keep their meaning. A key this Elite doesn't know is kept. A file from a newer format is copied aside and used as far as it is known, never emptied. | `core/elite/state.py` |
| Saved setups and restore points | `elite_setup` stays `1`. | `app/elite_app/bridge/setupfile.py` |
| The shared setup folder | `elite_same_setup` stays `1`. | `app/elite_app/bridge/samesetup.py` |
| `module.json` and `registry.json` | `manifest_version` and `registry_version` stay `1`. Fields are only added, and never required of an old file. | `core/elite/registry.py` |
| Commands, options, `--json` fields, exit codes | Only added. | `tests/core/test_stability.py` |
| Module ids | Never change: people's choices are kept by them. A module that takes over from others names theirs in `succeeds`, for good. | `modules/`, `core/elite/succession.py` |
| Oldest module versions | The same in all three packages, lower bounds only. | `packaging/elite.spec`, `packaging/deb/control.in`, `packaging/arch/PKGBUILD`, `core/elite/moduleversion.py` |

A new released version that people will update from belongs in `tests/smoke/upgrade-login`, when it changed what is
stored or how Elite is installed.
