# New GNOME versions

GNOME gets a new version every March and September. Each one can break extensions, and GNOME turns off
every extension that doesn't say it supports the version that is running. This page says what people can
count on, when things happen, and what has to be done for GNOME 52.

## What people can count on

Elite supports the newest GNOME (51 today), on the systems that ship it.

| System | When its GNOME changes | What Elite promises |
| --- | --- | --- |
| Fedora | with a new Fedora, twice a year | Elite and Dino's six modules are ready on the day that Fedora is released |
| Ubuntu | with a new Ubuntu, twice a year | the same, on the day that Ubuntu is released |
| Arch | with a normal system update, days or weeks after GNOME's own release | ready within days of the new GNOME reaching Arch, and a warning before the update as long as Elite isn't ready |

- **The warning on Arch.** Check for updates (`elite update --check`) says so when the next system update brings a
  GNOME that no published Elite supports yet. Nobody has to wait: settings stay, and the modules come back with
  the update that supports the new GNOME.
- **The four modules of other authors** (Dash to Panel, Just Perfection, Extension List, Deja Window) support a
  new GNOME when their authors say so on extensions.gnome.org. Elite can't promise a day for them. Until then
  GNOME leaves that one module off, the other modules work, and it comes back by itself once its authors
  publish. Elite's release notes name the ones that are still missing.
- **The previous GNOME** gets no new Elite versions once its successor is supported. What is installed keeps working.

## Calendar for GNOME 52

| When | What | What has to be true for Elite |
| --- | --- | --- |
| about 9 January 2027 | GNOME 52 alpha | the weekly test runs on it as soon as Fedora Rawhide has it; what breaks is fixed |
| about 30 January 2027 | GNOME 52 beta; GNOME stops changing features | all six modules say they support 52, or the weekly test fails |
| 25 February 2027 | Ubuntu 27.04 feature freeze | |
| about 27 February 2027 | GNOME 52 release candidate | the other four say so too, or the weekly test fails |
| 17 March 2027 | GNOME 52 | an Elite that supports 52 is published; Arch follows in days or weeks |
| 1 April 2027 | Ubuntu 27.04 beta | the Ubuntu packages are tried on it |
| 13 April 2027 (Fedora's target; it often moves a week or two) | Fedora 46 | the Fedora packages are published before this day |
| 22 April 2027 | Ubuntu 27.04 | the Ubuntu packages are published before this day |

Looked up on 2026-12-23. Check them again in January: [GNOME](https://release.gnome.org/calendar/),
[Fedora](https://fedorapeople.org/groups/schedule/f-46/),
[Ubuntu](https://documentation.ubuntu.com/release-notes/27.04/schedule/).

## What tells us in time

- **Every Monday**, `gnome-next.yml` uses all ten modules on Fedora Rawhide, once it has a newer GNOME than Elite
  supports. It fails when a module breaks. It also fails when one works but doesn't say it supports the new
  GNOME: Dino's six from the beta on, the other four from the release candidate on.
- **Every day**, `all-ten.yml` starts all ten on Fedora, Ubuntu and Arch as people get them. Arch's container has
  whatever GNOME Arch has, so it fails on the day Arch moves on and something isn't ready.
- **Before any distribution has it**, the same test runs on GNOME Shell's newest code: see
  [tests/smoke/all-ten](../tests/smoke/all-ten/README.md).

## What is known about GNOME 52 (2026-12-23, before its alpha)

GNOME Shell's own classes moved from `_init()` to normal constructors. An extension that builds on one of them
(a panel button, a menu row, an app icon) and still uses `_init()` stops with an error. Constructors work on
GNOME 51 as well.

| Module | On GNOME 52's code today |
| --- | --- |
| Clipperino, SoundMix, Tray Icons, Wheelguard | broke; mended in their repositories, reaches people with their next release |
| Fedora Glass, Spawn, Extension List, Deja Window, Just Perfection | work |
| Dash to Panel | breaks. Only its authors can mend it |

If Dash to Panel isn't ready in March, people on GNOME 52 have GNOME's own top bar and dash until it is.

## Steps for GNOME 52

In each of the six module repositories, by the beta:

1. Add `"52"` to `shell-version` in its `metadata.json` (Fedora Glass has two), once the weekly test says it works.
2. Release it. The packages are the same for both GNOME versions, so this can go out long before March.

In Elite, by GNOME 52's release:

1. Add `"52"` to `SUPPORTED_SHELLS` in `core/elite/__init__.py`, and to `shell_versions` in each
   `modules/*/module.json` whose module supports it. `tools/registry.py --check` says what is missing.
2. **Ubuntu, early.** Its packages live in a folder for each GNOME, so 52 gets `apt/gnome52/`: in `install.sh`,
   `packaging/deb/postinst`, `packaging/deb/build-deb.sh`, `packaging/elite-sign`, `packages.yml`, `release.yml`
   and `repo.yml`. The `postinst` line has to reach people while they are still on Ubuntu 26.10, because the
   installed Elite is what points a computer at the new folder when Ubuntu is upgraded.
3. Pin the new images (Fedora 46, Ubuntu 27.04, the newest Arch) in `ci.yml`, `packages.yml` and `all-ten.yml`,
   and in the modules' release workflows.
4. Merge, then move the commit that the six `release.yml` files name for `all-ten.yml` to the new one.
5. Release Elite, then check on fresh systems: install, and an upgrade from Fedora 45 and Ubuntu 26.10.

When Fedora 46 and Ubuntu 27.04 are out, GNOME 51 leaves `SUPPORTED_SHELLS` and the tests.
