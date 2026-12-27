# Elite architecture

Elite is a harness for seven GNOME desktop add-ons: one install, with one app to turn them on and off, open
their settings, reset them, and keep them up to date. Out of the box, each one starts with Dino's own
configuration. Elite itself ships no add-on. Each comes as a package of its own, from its own signed
repository, which the Elite package depends on.

| Module | Id | What it is | From |
| --- | --- | --- | --- |
| Everglass | `fedora-glass` | App + shell extension (glass look) | Dino: package `everglass` (`fedora-glass` before 2.0.0) |
| Spawn | `spawn` | Shell extension (app menu) | Dino: package `spawn` |
| Tray Icons | `trayicons` | Shell extension (status icons) | Dino: package `trayicons` |
| Clipperino | `clipperino` | Shell extension (clipboard history) | Dino: package `clipperino` |
| Wheelguard | `wheelguard` | App + user service + panel extension (mouse tools) | Dino: package `wheelguard` |
| SoundMix | `soundmix` | Shell extension + on-demand user service + mixer app (per-app volume; GNOME 51 only) | Dino: package `soundmix` |
| Everbar | `everbar` | Shell extension (taskbar, desktop tweaks, window memory, extension menu) | Dino: package `everbar` |

Until Everbar there were ten: Dash to Panel, Just Perfection, Deja Window and Extension List came from extensions.gnome.org.
Everbar took over from those four (section 5, "One module takes over from others").

This document is the contract the other parts of the project build on: the module manifest, the install
layout, the `elite` command and library, first-login setup, defaults, updates and security. Change it by
pull request, and bump `manifest_version` for any change that breaks existing manifests.

## 1. The big decision: a bundle, not a host extension

There are two ways to put these extensions into one unit.

1. **One host extension that loads the others inside itself.** Rejected. Every extension is written to be
   its own extension: it subclasses GNOME's `Extension` class, finds its files, settings, translations and
   preferences window through its own UUID and folder, and other extensions find it by UUID (Spawn and
   Everglass both look up the taskbar that way). Loading them inside a host breaks all of that, means
   patching every one of them on every update, and makes one crash take down all
   of them. It would also mix GPL code into an Apache-2.0 extension.
2. **A bundle of real extensions, managed together.** Chosen. Each extension is installed exactly as its
   authors built it, under its real UUID, as a normal extension. Elite adds a thin layer on
   top: a package that brings them, a registry that describes them, a
   library and `elite` command that drive them through GNOME Shell's own D-Bus interface, and the control app.

What this buys: native behaviour (GNOME's own enable/disable, each extension's own preferences window),
fault isolation (GNOME Shell disables one broken extension, not all), upstream updates without patches,
clean licensing, and nothing in Elite that runs inside GNOME Shell.

## 2. Parts

```
Elite package (rpm / deb / pkg, one signed repository)           ships no module; depends on the seven below
├── Dino's defaults               /usr/share/glib-2.0/schemas/90_elite.gschema.override
│                                 (the modules' schemas; see section 7)
│                                 /usr/share/elite/modules/<id>/ (default files, icon)
├── registry                      /usr/share/elite/registry.json (all seven modules)
├── core library `elite`          /usr/share/elite/lib/elite/
├── command                       /usr/bin/elite
├── control app                   (see app/; launched from the app grid)
├── takeover unit                 /usr/lib/systemd/user/elite-takeover.service
├── undo helper                   /usr/libexec/elite-module-version, with its polkit action (section 8)
├── same-setup units              /usr/lib/systemd/user/elite-same-setup.{path,timer,service} (at rest until a folder is picked)
└── first-login setup             /etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop → `elite setup`

Seven packages of Dino's, each from its own signed repository (package name = module id)
└── fedora-glass  trayicons  soundmix  clipperino  spawn  wheelguard  everbar
    each installs its extension (/usr/share/gnome-shell/extensions/<uuid>/), its GSettings schemas
    (/usr/share/glib-2.0/schemas/), and its app, service, udev, polkit and unit files; each brings its own
    repository file, so `dnf upgrade`, `apt upgrade` and `pacman -Syu` update it on its own
```

Everything Elite installs is root-owned and read-only. At run time Elite talks to GNOME Shell and GSettings
as the logged-in user. The only privileged actions are the ones Everglass and Wheelguard already perform
through their own polkit policies, package updates, which go through the system package manager, and one of
Elite's own: undoing a module's update, with a small helper that asks for the password every time (section 8).

## 3. Repository layout

```
docs/ARCHITECTURE.md        this file
schema/module.schema.json   JSON Schema for module.json (editor help; the Python validator is authoritative)
modules/<id>/
    module.json             the manifest (section 4)
    defaults.ini            Dino's settings, `dconf dump <schema path>` format (section 6)
    defaults/…              default config files for apps that don't use GSettings
    icon.svg                optional module icon
vendor/<id>/                a copy of the module's upstream source at the pinned commit, for Elite's checks; not packaged
vendor/<id>/<major>/        …or one tree per GNOME major, for modules whose upstream ships per-version releases
core/elite/                 the core library and `elite` command (Python 3, PyGObject, no other deps)
tools/
    install.py              installs the core, registry and app into a DESTDIR (used by every package)
    registry.py             validates every manifest and writes registry.json
    vendor.py               verify / check-updates / update / build for vendored upstreams
app/                        the control app (Qt Quick on PySide6)
packaging/                  rpm spec, Debian packaging, PKGBUILD, repository scripts
tests/                      tests for the core (tests/core) and others
```

## 4. Module manifest: `modules/<id>/module.json`

One file per module describes what it is, where it came from, how to turn it on, where its settings
live and what it replaces. It is data only: the single field that names a program is `setup_command`,
which must be an absolute path under `/usr`, runs without a shell, and is read from the root-owned
registry, never from the user's home.

```json
{
  "manifest_version": 1,
  "id": "everbar",
  "name": "Everbar",
  "summary": "The taskbar, with window previews and more.",
  "category": "panel",
  "origin": "own",
  "license": "GPL-2.0-or-later",
  "homepage": "https://github.com/djshiye/Everbar",
  "version": "1.0.0",
  "upstream": {
    "repo": "https://github.com/djshiye/Everbar",
    "branch": "main",
    "ref": "0123456789abcdef0123456789abcdef01234567",
    "tree_sha256": "…64 hex…"
  },
  "shell_versions": ["51"],
  "extension": {
    "uuid": "everbar@djshiye.github.io",
    "schemas": ["org.gnome.shell.extensions.everbar"],
    "prefs": true
  },
  "settings_ui": "extension-prefs",
  "defaults": { "dconf": "defaults.ini" },
  "enabled_by_default": true,
  "replaces": ["ubuntu-dock@ubuntu.com", "dash-to-dock@micxgx.gmail.com"],
  "succeeds": [
    { "id": "dash-to-panel", "name": "Dash to Panel", "uuid": "dash-to-panel@jderose9.github.com", "part": "bar" }
  ]
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `manifest_version` | yes | Always `1` for this format. |
| `id` | yes | Lowercase letters, digits and `-`; same as the folder name. Stable forever: user state is keyed by it. |
| `name`, `summary` | yes | Shown in the app. Plain words, no trailing period in `name`. |
| `category` | yes | `appearance`, `panel`, `windows`, `input` or `tools`. Groups modules in the app. |
| `origin` | yes | `own` (Dino's projects) or `third-party`. |
| `license` | yes | SPDX expression of the module's own license. |
| `authors` | no | List of names, shown on the About page. |
| `homepage` | yes | `https://` URL. |
| `icon` | no | A themed icon name (`io.github.djshiye.Wheelguard`) or a file in the module folder (`.svg` or `.png`). The app falls back to a category icon. |
| `version` | yes¹ | The upstream version shipped, as people know it (`74`, `1.8.0`). |
| `upstream.repo` | yes | `https://` URL of the source repository. |
| `upstream.tag`, `upstream.branch` | no | Release tag or branch the pin came from, for people. |
| `upstream.ref` | yes¹ | Full commit id: 40 hex characters, or 64 for SHA-256 repositories (Elite and Tray Icons are). This, not the tag, is what is pinned. |
| `upstream.tree_sha256` | yes¹ | SHA-256 over `vendor/<id>/` (computed by `tools/vendor.py`). CI fails if the vendored files and this hash differ. |
| `upstream.variants` | no | For upstreams that ship one release per GNOME major: an object keyed by major (`"50"`, `"51"`), each holding its own `tag`, `ref`, `tree_sha256` and `version`, vendored in `vendor/<id>/<major>/`. Replaces the top-level `ref`/`tree_sha256`/`version`. Only majors Elite supports are vendored. |
| `upstream.paths`, `upstream.exclude` | no | Runtime paths copied from upstream, and relative paths or globs left out (for `tools/vendor.py`). |
| `upstream.tag_pattern` | no | Regular expression that finds new release tags; `{major}` stands for a GNOME major in variant modules. |
| `upstream.license_file`, `upstream.license_sha256` | no | The upstream license file and its hash. `tools/vendor.py` flags an update that changes it, so a license change is never merged unnoticed. Variants may carry their own `license_sha256`. |
| `shell_versions` | yes | GNOME Shell majors the module supports. Must include at least one major Elite supports (section 7); a package for a major the module leaves out does not carry it. |
| `extension` | no² | `uuid`, `schemas` (GSettings schema ids, may be empty), `prefs` (whether it has a preferences window) and optional `installed_by`: `package` (default: the Elite package installs it system-wide) or `app` (the module's app installs it in the user's home folder through `setup_command`, as Everglass does; Elite then treats that copy as the real one). |
| `app` | no² | `desktop_id` of the module's app, e.g. `io.github.djshiye.LiquidGlass.desktop`. |
| `service` | no² | `unit` and `scope`. Only `"user"` scope is allowed: Elite never starts system services. |
| `settings_ui` | yes | What the app's Settings button opens: `extension-prefs` (the extension's own window), `app` (launches `app.desktop_id`) or `none`. |
| `defaults.dconf` | no | Dino's settings for the module's schemas (section 6). |
| `defaults.files` | no | `[{"src": "defaults/settings.json", "dest": "liquid-glass/settings.json"}]`: `src` relative to the module folder, `dest` relative to `$XDG_CONFIG_HOME`. Copied at first login only when the user has no such file. |
| `enabled_by_default` | yes | Whether first-login setup turns the module on. |
| `succeeds` | no | Modules of an earlier Elite that this one takes over from (section 5): each with its `id`, `name`, `uuid`, the `part` of this module that does its job, and optional `tray_item`, its name in Tray Icons' order. |
| `replaces` | no | Extension UUIDs that clash with this module. Elite turns them off while the module is on, remembers that it did, and turns them back on when the module is turned off. |
| `setup_command` | no | Absolute argv (no shell) run once per user, unprivileged, by `elite setup`, after defaults are in place, e.g. Everglass applying its theme. 120-second limit. |

¹ Unless `upstream.variants` is used. ² At least one of `extension`, `app`, `service`.

The manifests are validated by `elite.registry.validate_manifest()` (authoritative, used by the build
and at run time) and described by `schema/module.schema.json` for editors. At build time
`tools/registry.py` validates all of them, resolves `variants` for the target GNOME major, and writes
`registry.json`:

```json
{
  "registry_version": 1,
  "elite_version": "0.1.0",
  "shell_major": "51",
  "modules": [ { …each manifest with variants resolved, plus "module_dir": "/usr/share/elite/modules/<id>" } ]
}
```

The library and app read only `registry.json`. When run from a git checkout (`ELITE_DEV=1` or no
installed registry), the library builds the same registry from `modules/` on the fly.

## 5. Lifecycle

**Install.** `dnf install elite`, `apt install elite` or `pacman -S elite` (`install.sh` does the one-time
repository setup: Elite's repository and the seven module repositories, so the package manager can resolve
Elite's dependencies). The Elite package depends on the packages `fedora-glass`, `trayicons`, `soundmix`,
`clipperino`, `spawn`, `wheelguard` and `everbar`, so installing it installs all seven, each from its own repository,
and each module package brings its own repository file (dnf, apt) so it updates on its own afterwards. The
package replaces, provides and obsoletes nothing: a module package is the same package on its own as under
Elite. (A module that isn't a package, `"origin": "third-party"`, would be installed by `elite setup` from
extensions.gnome.org for the person, at the first login, as four were until Everbar. No module is one today.)

**Upgrading from Elite 0.1.x.** Until 0.2.0 one `elite` package carried all ten modules. The module
packages take over those files in the same transaction (their debs declare `Replaces`/`Breaks: elite (<< 0.2.0~)`,
Clipperino's rpm `Conflicts: elite < 0.2.0`), so a module's files move from the old `elite` to its own package
in one upgrade. Elite 0.1.6 had added the module repositories so the package manager can find them: on
Fedora `/etc/yum.repos.d/elite-modules.repo` (0.2.0's rpm no longer owns it, so the upgrade removes it),
on Ubuntu `/etc/apt/sources.list.d/elite-modules.sources` (0.2.0's `postinst` removes it, each module deb having
brought its own source), and on Arch the module blocks in `/etc/pacman.conf`, which stay, because a pacman
package cannot add a repository and is how Arch keeps finding module updates (`elite.install` adds any that
are missing).

**A new module's repository comes one version ahead.** A package manager can't install a package from a repository that it
doesn't know yet. So the Elite before the one that needs a new module brings that module's repository, in the same three
ways as 0.1.6: 0.9.4 did it for Everbar. The next Elite takes it away again, because the module's package brings its own
([AUTO-UPDATES.md](AUTO-UPDATES.md)).

**One module takes over from others (`succeeds` in module.json, `core/elite/succession.py`).** Everbar does the work of
Dash to Panel, Just Perfection, Deja Window and Extension List. `succeeds` names each with the part of Everbar that does its
job. For each person, once:

- *It asks first.* Someone who has an old extension on keeps everything as it is until they answer in the app ("Switch Dash
  to Panel to Everbar?", `SwitchSheet.qml`). The question and the answer are in the state file (`offered`). Turning Everbar on,
  in the app or with `elite enable everbar`, is a yes at any time. A no is kept, and installing Elite again asks again.
  Nobody is asked who had all of them off, who uses Everbar already or turned it off, or whose old copies are gone. While the
  question is open, setups, restore points and shared setups leave Everbar out.
- *A yes* turns the new module on and the old ones off, at once. If this GNOME session doesn't know the new module yet, it
  waits for the next login. There `elite takeover --login`, before GNOME Shell starts, moves the old copies to
  `~/.local/share/elite/backup`.
- *The old copies are deleted* by `elite setup` at the first login on which GNOME reports the new module running
  (`remove_copies`). If it fails to start, they are still there, and `elite takeover --restore dash-to-panel` puts one back.
  Elite 1.0.0 kept them: the same step deletes those. It deletes only what the switch itself saved: not what an ordinary
  takeover saved (below), nor a copy the person brought back.
- *A copy from a system package* belongs to everyone on the computer. Elite turns it off for this person and never removes
  it: the question names it, with the command that does (`system_packages`).
- *Settings:* Everbar itself reads what the person set in each old extension, when it first starts, and never changes it.
- *On or off:* a part whose extension was off stays off (Everbar's `parts-off`). With all of them off, Everbar stays off.
- What the old ones had replaced (Ubuntu's dock) comes back when the new module is turned off.
- An old extension that someone puts back, or installs again, does its own job again, and Everbar's part for it waits.
- The records of the old modules stay in the state file, so an older Elite still knows them.

**Taking over copies someone already has (`elite takeover`).** Elite never leaves two copies of one of
its extensions. Copies installed as packages are swapped out by the package manager at install (above).
Copies in the home folder (from extensions.gnome.org, an install script, or by hand) would otherwise win
over Elite's, since GNOME Shell prefers `~/.local/share/gnome-shell/extensions/<uuid>` to the system copy
with the same UUID. So at every login, before GNOME Shell starts, the user unit `elite-takeover.service`
(ordered `Before=gnome-session-pre.target`, and wanted by it from the package) runs
`elite takeover --login`, which moves each such copy to `~/.local/share/elite/backup/<time>/<uuid>` and
records it in the state file. Only Elite's copy loads, from that very login.

- Nothing else changes. Settings live in dconf and `~/.config`, not in the extension folder, and the UUIDs
  are the same, so settings and on/off choices carry over. `elite setup` keeps a module off when the
  person had it off (in `disabled-extensions`, or a taken-over copy that wasn't on); `--force` ignores that.
- Left alone: a module from extensions.gnome.org (none today),
  a module whose own app installs its extension per user (Everglass, `installed_by: app`),
  a copy for which Elite has no installed copy, and a copy the person chose to keep (below).
- The person is told once. `elite setup`, run by autostart once GNOME Shell is up, sends one notification
  as the Elite app ("Elite took over 5 extensions you already had"); clicking it opens the app. The app's
  overview shows a note with **Details**: each extension with its old and new version, **Put back** for
  each, and the backup folder. The main menu keeps that list ("Extensions you already had").
- **Put back** (`elite takeover --restore <id>`) moves the latest saved copy back, and Elite leaves it
  alone from then on; the module's page says so and offers **Use Elite’s copy**
  (`elite takeover --use-elite <id>`), which moves it to the backup again.
- It never holds up a login: on any error the copy stays in use, and the next login tries again.

**The glass login screen after the switch on Arch (`elite login-glass`).** Elite 0.1.x replaced a standalone
`fedora-glass` package, and on Arch pacman removed the old package first, so its removal script turned the
glass login screen off, with nothing recording that it was on. (From 0.2.0 Elite replaces nothing: `fedora-glass`
is a dependency, and the standalone package is the same package, so installing Elite no longer removes it.) The per-user look comes back by itself (`elite setup` runs `fedora-glass apply`); the login
screen needs root, so Elite asks once:

- `elite setup` reads pacman's log (`/var/log/pacman.log`, readable by anyone). When the transaction that
  installed Elite also removed `fedora-glass`, and Everglass's helper (`fedora-glass-login status`, no
  root) says the glass login screen is off and can be turned on, it sends one notification, and the app's
  overview shows a card with **Turn on** and **No thanks**. Without a pacman log (Fedora, Ubuntu) nothing
  happens.
- **Turn on** runs Everglass's own code without a window (`core/elite/glass_login_on.py`: its `Backend`
  with `start=False`), so the look, the copy of the wallpaper, the password prompt and the trial are those
  of Everglass's own button. If that code can't run, the app opens Everglass at its Lock page.
  `tests/core/test_loginglass.py` checks the names it relies on against Everglass's source.
- The same notice and card also say when Everglass's safety check turned the glass off (with the reason, once
  each time it happens), and offer the glass once on PCs where it was never on. Nothing turns it back on
  without the person.
- **Out of the box:** the first install of Elite (never an update) runs `packaging/login-glass-first-install.sh` as
  root, which asks Everglass's helper to turn the glass on, with its usual checks and trial.
  `tests/smoke/login-logout` starts that login screen, logs in and out, and brings it back.
- The answer is kept in the state file (`login_glass`). Finding the glass already on counts as an answer,
  so turning it off on purpose later never brings the reminder back.

**First login (`elite setup`).** An autostart entry runs `elite setup` at each login; it only does work
for modules it hasn't set up before for this user (state in `~/.local/state/elite/state.json`). For each
new module, in order:

1. apply defaults that schema overrides can't express: relocatable dconf sections (only where empty) and
   `defaults.files` (only where absent);
2. run `setup_command` if any;
3. if `enabled_by_default`: turn off the extensions in `replaces` (recording them), enable the extension,
   enable and start the user service.

A module added by a later Elite release is set up the same way the first time the user logs in after the
update. A module the user turned off stays off: setup never touches a module twice.

**Enable / disable.** `elite enable <id>`, `elite disable <id>`, or the app's switch. The library calls
GNOME Shell's `org.gnome.Shell.Extensions` D-Bus interface inside the Shell (bus name `org.gnome.Shell`,
path `/org/gnome/Shell`: `EnableExtension`, `DisableExtension`, `GetExtensionInfo`), which takes effect at
once and keeps both `enabled-extensions` and `disabled-extensions` right (the second wins over the first,
so writing only `enabled-extensions` is not enough). Preferences windows open through the Shell's separate
helper (`org.gnome.Shell.Extensions` at `/org/gnome/Shell/Extensions`), which runs them outside the Shell. If the Shell isn't running, or
doesn't know the UUID yet (an extension installed during this session is only picked up at the next
login), the library writes the two keys itself and reports that a log-out is needed. Disabling also
stops the module's user service and turns back on what `replaces` had turned off, unless the user has
since changed that extension themselves.

**Settings.** The app's Settings button opens the extension's own preferences window through
`OpenExtensionPrefs`, or launches the module's app. Those windows are the native, upstream-maintained
UI. The app may also show an "Advanced" page generated from the GSettings schemas.

**Reset.** `elite reset <id>` puts the module's GSettings keys back to Dino's configuration, not to the upstream
author's. Those are the schema defaults (section 6), so a plain reset does it. With
`--files`, it also restores `defaults.files` (after asking).

**The same setup on every computer.** Someone with more than one computer can pick a folder that they already
sync (Nextcloud, Syncthing, Dropbox, a shared drive), and their Elites keep each other the same through it.
Elite has no server for this and sends nothing itself.

- *One file per computer.* Each writes only `elite-<its id>.json`, so two computers never write the same
  file, and a sync app never has a conflict to solve. A file holds the settings a setup file holds (never history or
  the monitor's serial number) and which modules were switched in Elite, each with a time and the id of the
  computer that set it.
- *The newest change wins*, per setting, on every computer alike. The time is a logical one: always later than
  anything seen before, so a wrong clock can't win or lose. A setting put back to its default travels too. A
  file with times more than a year ahead is left out, and the sheet says whose clock to look at.
- *On and off travel when you switch a module in Elite*, never because GNOME stopped it. Nothing shows such a switch
  later, so it is written down at once (`same-setup-turned.json` in `~/.local/state/elite`) and stays there until a look has
  been saved with it: a full disk, or a folder that doesn't answer while Elite closes, never loses it.
- *Two setups are never mixed.* Computers that share one are a group, named by when and where it began. One that finds
  an older group in the folder asks whose setup they share, also when the sync app brought those files only after it
  had started a group of its own.
- *What Everglass works out stays on its own computer.* While it is on, the colours and shapes it gives Everbar
  and Spawn (`GLASS_KEYS` in `setupfile.py`) neither go out nor come in. Switched off, they stay as it left them until
  someone chooses another one.
- *What comes in is checked like a setup file someone sent you*: real files only, with a limit for each (512 kB) and
  for all of them (4 MB), each value against its setting's type, range and choices. Commands this computer doesn't
  have wait for a yes, which is for those very commands. A value this version doesn't know waits until this computer has
  a newer Elite. A computer's name is a few plain words, and stands in quotation marks where Elite asks for that yes.
- *A mishap doesn't travel.* If a module's settings, or most settings, are suddenly back at their defaults, and not
  through Elite (a new home folder, a reset dconf), nothing is sent until the person says whether that was meant.
- *While the app is open* it watches the folder itself and says what came in, with Undo. *While it is closed*,
  systemd does: `elite-same-setup.path` watches the folder (through a link in `~/.local/state/elite`, so the
  unit is the same for everyone), `elite-same-setup.timer` looks once after login and every half hour (for
  changes made in a module's own settings window), and both start `elite-app --same-setup`, which has no
  window, no network and no way to more rights. A lock keeps two looks apart. All three units rest until a folder
  is picked, and `tests/smoke/same-setup` runs them on a real systemd user manager.

**Health.** `elite status` reports, per module: not installed, active, inactive, error (with GNOME
Shell's error text), out of date for this GNOME, shadowed by a copy in `~/.local/share/gnome-shell/extensions`
(a user copy with the same UUID wins over the system one; Elite takes it over at the next login, and a
copy the person chose to keep is reported as information only), a clashing
extension still on, user extensions turned off globally, and "log out to finish" (the version GNOME Shell
has loaded differs from the one on disk).

**Removal.** Removing the package removes every system file. What is the person's own needs a step before it, in
their session: `elite setup --leave`, which `install.sh --remove` runs. It turns the modules off and what `replaces`
turned off back on, notes what was on (`left` in `state.json`), and removes any extension that setup
installed from extensions.gnome.org (`"from": "elite"` in the set-up record). Those that were there before Elite stay, but for the ones a switch
removed: it says where to get them. Where no record says
(Elite 0.5 and older kept none), it asks, and without a terminal they stay. Settings are kept, as with any GNOME app.

**Installing again.** The packages write `/var/lib/elite/installed` at a first install only, never at an update. A
set-up record older than that file is from before a removal, so setup does that module once more by the same rules:
settings stay, what was on (`left`, or GNOME's own list) comes back, and what the person had off stays off.

## 6. Defaults: Dino's configuration out of the box

- **GSettings modules (most of them).** `modules/<id>/defaults.ini` holds Dino's settings in
  `dconf dump` format relative to the module's schema path (`[/]` is the schema root). At build time the
  packaging turns all of them into one `/usr/share/glib-2.0/schemas/90_elite.gschema.override`, which
  changes the *defaults* of those schemas. Users' own changes are kept, "Reset" goes back to Dino's
  settings, and nothing is written into anyone's dconf database. This is why each module's package must
  read its schema from the system schema directory: an extension folder must not contain `schemas/`
  (GNOME then reads that folder instead, and the override is ignored).
- **Relocatable sections** (settings stored under dynamic paths, e.g. per-folder entries) can't be set by
  overrides. `elite setup` loads them into dconf, only where the user has nothing there yet.
- **Apps with their own config files** (Everglass, Wheelguard): `defaults.files` are copied into the
  user's config folder at first setup, only if absent.
- **Which modules are on:** `enabled_by_default`, applied per user by `elite setup`.
- The repository is public, so defaults carry settings only: no history, window titles, paths with a
  user name, tokens or anything personal. Reviewers check this on every defaults change.

## 7. Supported GNOME versions and distributions

| Distribution | GNOME Shell |
| --- | --- |
| Fedora 45 (the target Fedora) | 51 |
| Fedora 44, Ubuntu 26.04 LTS | 50: no longer supported (19 December 2026); `apt/` keeps Elite 0.1.5 for PCs that have it |
| Ubuntu 26.10 | 51 (signed repository `apt/gnome51/`) |
| Arch Linux | current stable (51) |

- Ready-made packages are built for x86_64. The Elite package holds no compiled code, but is built per
  architecture like the module packages it depends on (Wheelguard's service and SoundMix's engine are Rust
  programs); elsewhere, `install.sh --from-source` builds Elite for the machine (the module packages must
  exist for it too).
- Ubuntu gets one Elite package per GNOME major, each in its own signed flat repository. Each `.deb`
  carries the source for its own repository.
- **The defaults override** (`90_elite.gschema.override`, made by `packaging/make-override.py`) covers the
  modules' schemas, which their packages install system-wide. The override names schemas the Elite package does not install:
  the build checks its keys against the schemas in `vendor/` (the files the module packages install), and on a
  real system the distro's glib trigger compiles the schema folder after every package of the transaction is in,
  and glib ignores a section whose schema is not installed, so the order of the packages does not matter.

- Elite's supported set is `SUPPORTED_SHELLS = ("51",)` in `core/elite/__init__.py`. Every
  module's `shell_versions` must include at least one of them. A module that leaves a major out is
  left out of that major's package: its registry, extension, system files and defaults.
- Packages require `gnome-shell >= 51` and set **no upper bound**: an upper bound would block a distro
  upgrade. On a newer GNOME, GNOME Shell itself marks extensions without support as out of date, and
  `elite status` and the app say which ones and that an Elite update is coming.
- A new GNOME major is added when it reaches beta: CI tests against it, modules are bumped, and the
  major is added to `SUPPORTED_SHELLS`. The oldest major is dropped when no supported distribution ships
  it any more.

## 8. Updates and maintenance

**Independent updates.** From 0.2.0 each module is released and updated on its own, as its own
package from its own signed repository (the same key as Elite's); a new version of one is not a new Elite
release. Elite's registry records which module versions it was tested with, but does not hold a module back.

**The copies in `vendor/`.** Until 0.2.0 Elite's package was built from them. Now nobody gets them: they stay as a
record of the versions Elite's settings and checks were written for. The defaults override is checked against the
modules' schemas there, and the app's tests read them. Each copy is one upstream commit, named in
`module.json` (`upstream.ref`) with a hash of its files, and CI checks that the files and the hash match
(`tools/vendor.py verify`). Spawn's copy is its compiled release build.

**No upstream watch.** Nothing looks for new upstream releases by itself, and nothing needs to: people get each
module's newest release without Elite (above). `tools/vendor.py check-updates` lists what is newer than the copies,
and `sync` refreshes one, both by hand. So the copies can be older than what people have. The weekly
`gnome-next.yml` run is about the next GNOME, not about new module releases ([AUTO-UPDATES.md](AUTO-UPDATES.md)).

**Release.** Merging a change of `VERSION` to `main` starts the Release workflow. It builds and tests the rpm, deb and
Arch packages and makes a draft release with them, unsigned, and with that version's part of
[CHANGELOG.md](../CHANGELOG.md) as its notes. Dino's PC checks and signs them, and only then is the release public and
in the repository on GitHub Pages ([SIGNING.md](SIGNING.md)).

**On the user's machine.** Updates of Elite and of each of the seven module packages arrive with normal system
updates (`dnf upgrade`, `apt upgrade`, `pacman -Syu`, or GNOME Software). `elite update --check` asks PackageKit whether a newer `elite` is
available (read-only, no password). `elite update` asks PackageKit to install it, which shows GNOME's
own password prompt. On Arch, where PackageKit is not the norm and partial upgrades are unsupported,
both report the command to run (`sudo pacman -Syu`). An Elite installed from a package file rather than
from the repository (PackageKit reports apt's `local` or dnf's `@commandline` origin; on Arch, `pacman -Qm`
lists it) can't receive updates, so both say exactly that instead of "up to date". After an update, GNOME
Shell keeps running the old extension code until the user logs out; `elite status` and the app say so.

**Undoing a module's update** (`core/elite/undo.py`, `elite undo`, and in the app the Updates page and a module's
own page). It puts the version before back, and skips the bad one until a newer one is out. Settings stay as they
are, and the app keeps a restore point of them first. Elite writes down in its state which version an update
replaced, on this computer.

- *The packages.* Each module's repository keeps up to its last three releases, so the system's package manager puts
  an earlier one back itself, or the newest again, by its number. It comes from the module's own repository and has to
  be signed, also on a system whose settings would let an unsigned one in. That step runs as root, in
  `/usr/libexec/elite-module-version` (`core/elite/moduleversion.py`), through pkexec, with a polkit action for each
  module, so that the password dialog names it. It is told both versions, the one to go back from and the one to go
  back to, and does nothing if another one is installed by then. First the newer versions are skipped, then the change
  is made. If it fails, what is skipped is put back as it was. What is installed at the end counts, not the exit
  status: dnf and apt also end with an error when a removal script of the bad version fails or another package is half
  installed. It works in a process and a session of its own, with none of the caller's environment, limits or signals,
  so closing the app or Ctrl-Z in a terminal never leaves the package manager half-way with its lock held. On Fedora it
  then has PackageKit, if that runs, read everything anew (`pkcon refresh`, which nobody waits for). dnf tells
  PackageKit about each change, but its dnf5 part drops that within five seconds of the last one and never makes up for
  it, so GNOME's Software could go on offering the version that was just undone.
- *A package with a new name.* A module keeps its id for good: saved setups, shared folders, restore points and
  Elite's own records know it by that. Its package can be renamed, as `fedora-glass` is from its version 2.0.0 on
  (`everglass`). `RENAMED` in `core/elite/moduleversion.py` is the one list of that, and `install.sh` has its own
  (`PACKAGES`). The name that is installed counts. Going back never crosses the change of name.
- *Skipping* is two entries in dnf's `versionlock.toml` (everything after the version you went back to, up to the bad
  one, for whichever Fedora it was built), a pin for each version in `/etc/apt/preferences.d/00-elite-skip.pref`, or,
  on Arch, `IgnorePkg` with a pacman hook that ends it once a newer version is out (pacman can only skip by name; its
  hooks run when it changes something, so that takes one update of anything, or "Use the newest version" in Elite).
  There is no second list. Version locks and pins of your own stay to the letter. One for the same module would be
  stronger than Elite's, so then nothing is changed and Elite says why. As Elite is removed, nothing is skipped any
  more.
- *A module from extensions.gnome.org* (none today). GNOME replaces them as you log in and keeps nothing, so
  `elite takeover --login`, which runs before GNOME Shell, keeps a copy of the version that is there, in
  `~/.local/share/elite/versions/`: at most the one in use, the one before it and the one being skipped. The copy
  that is put back carries the number of the version it was put back from, because that is what GNOME asks the site
  with: it is up to date until a newer one is out, and GNOME then brings that by itself. The new folder is whole and
  on the disk before it takes the old one's place; a change that a crash or a power cut stopped is taken back at the
  next login. If the extension's files are damaged, Check and repair puts back the kept copy.
- *Saying so.* `elite setup` runs at every login. When a module that was updated in the last two weeks doesn't start
  any more, it sends one notification for that update, which opens the module's page. `elite status` and Check and
  repair say it as well.

## 9. The `elite` command and library

The library is the one place that knows how to drive modules. The app imports it; the command is a thin
wrapper over the same calls, with `--json` output for scripts.

| Command | Does |
| --- | --- |
| `elite list [--json]` | Every module with its state. |
| `elite status [--json]` | Health checks (section 5). Exit code 1 if something needs attention. |
| `elite enable <id>…` / `elite disable <id>…` | Turn modules on or off. |
| `elite settings <id>` | Open the module's settings window or app. |
| `elite reset <id> [--files] [--yes]` | Back to Elite's defaults. |
| `elite setup [--force] [--undo \| --leave]` | First-login setup (section 5). `--undo`: everything Elite turned on goes off. `--leave`: the same before removing Elite, and any extension Elite installed from extensions.gnome.org goes too. |
| `elite takeover [--check \| --list \| --restore <id> \| --use-elite <id>]` | Move separate copies of Elite's modules out of the home folder (section 5), list them, or put one back. |
| `elite login-glass [--on \| --dismiss]` | Arch, after the switch from the `fedora-glass` package: show the reminder, turn the glass login screen back on, or stop the reminder (section 5). |
| `elite update [--check] [--json]` | Check for, or start, an Elite update. |
| `elite repair [--check \| --report] [--yes]` | Find what is missing, clashing or stopped, and fix it; only look; or print a report for a bug report. |
| `elite undo [<id> \| --newest <id>] [--json]` | Which modules' updates can be undone; put the version before an update back; or the newest again (section 8). |
| `elite version` | Elite version and GNOME Shell version. |

```python
from elite import registry, modules

reg = registry.load()                    # Registry: .elite_version, .modules, .get(id)
mgr = modules.Manager(reg)               # talks to GNOME Shell over D-Bus, falls back to GSettings
mgr.statuses()                           # [ModuleStatus(id, state, enabled, error, shadowed, needs_relogin, …)]
mgr.enable("spawn")                      # -> ChangeResult(changed, needs_relogin, messages)
mgr.disable("spawn")
mgr.open_settings("spawn", parent_window="")   # parent_window: "wayland:<handle>" or "x11:<xid>" or ""
mgr.reset("spawn")
mgr.health()                             # [Issue(severity, module_id, code, message)]
mgr.watch(callback)                      # callback(uuid) on ExtensionStateChanged
```

## 10. Testing

- `python3 -m unittest discover -s tests/core -t tests/core`: the core's unit tests. They run the real
  D-Bus code against stand-ins for GNOME Shell and PackageKit on a private bus, and GSettings with the
  memory backend, so they need only `python3-gi`, `dbus-daemon` and `glib-compile-schemas`.
- `tests/smoke/core-e2e/run.sh`: the `elite` command against a real, headless GNOME Shell in a disposable
  container: turning modules on and off, turning clashing extensions off and back on, error and
  out-of-date reporting, "starts at next login", the preferences window, reset to Elite's defaults,
  taking over an older copy in the home folder before the Shell starts (Elite's copy loads, still on),
  and first-login setup (keeping what the person had off) and undo. Passes on GNOME 46 and 50.1.
- `tests/smoke/all-ten`: Elite and all seven modules as people get them, used in a real GNOME on Fedora, Ubuntu and
  Arch: every day, and before each release of one of the modules. `tests/smoke/gnome-next` does the same on
  Fedora Rawhide's GNOME every week ([GNOME-VERSIONS.md](GNOME-VERSIONS.md)).
- `tests/smoke/undo-update`: a module's update undone and had back with the system's own package manager and the
  modules' signed packages (see its README).
- `tests/smoke/headless-shell.sh`: Everbar's copy in `vendor/` starts without errors and its settings window opens.
- `tests/smoke/upgrade-login`: real logins before and after an update from older Elites, the hand-over to Everbar included.
- `python3 -I tools/registry.py --check`: every manifest is valid for every supported GNOME major.

## 11. Security

- **Signed packages only.** Elite and its seven modules reach a machine only as signed packages. Elite never downloads or
  unpacks code itself. The modules run inside GNOME Shell, as every extension does, with the rights of the person logged in.
- **Reviewable copies.** The copies in `vendor/` are pinned to a full commit id and hash-checked by CI. They are what
  Elite's checks read, not what people install (section 8).
- **Declarative manifests.** Manifests are data, validated strictly; unknown fields are rejected. The one
  command field is an absolute `/usr` argv with no shell, read only from the root-owned registry.
- **One small step as root.** The library, command and app run as the user. Elite installs no setuid files, no
  system services and no polkit rules, and only user-scope services can be managed. Its polkit actions undo a
  module's update (section 8). They ask for an administrator's password every time, name the module, and are only for
  the person at the screen. The helper behind them takes one of seven module names, a word and two version numbers, and
  nothing else: no option, path or address. The version must be older than the installed one, come from the module's
  own repository and carry its signature, and no other package may be removed.
- **No secrets on GitHub.** The signing key stays on Dino's PC: it is not in this repository, not in
  GitHub Actions' secrets, and not on the website. Packages are signed on that PC ([SIGNING.md](SIGNING.md)). Defaults
  are reviewed for personal data before they land. To report a security problem: [SECURITY.md](../SECURITY.md).
- **Small local state.** `~/.local/state/elite/state.json` (mode 0600, folder 0700) holds what Elite
  did on this computer: module ids, versions, times and set-up errors, the UUIDs Elite turned off, where a copy it
  moved aside is kept, and your answers to its one-time questions. No settings. It is written atomically.

## 12. Licensing

Elite's own code (core, app, tools) is Apache-2.0. Each module keeps its own license, as in its
repository. Modules stay separate programs that Elite talks to only over D-Bus and
GSettings; Elite never imports or links their code. The Elite package holds only Elite's own code, and each module
brings its own license. [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) names the source and license of the copies in
this repository. Elite changes no module: a fix goes to the module's own project.

## 13. Who builds what

| Area | Owner (project thread) |
| --- | --- |
| This document, `schema/`, `core/elite/` (except `defaults.py`), `tools/install.py`, `tools/registry.py`, core tests | Core harness |
| `modules/` and `vendor/` for Everglass, Spawn, Tray Icons, Clipperino, Wheelguard, SoundMix, Everbar, `tools/vendor.py` | Dino's own extensions |
| `app/` | Control app |
| `packaging/`, `core/elite/defaults.py`, `defaults.ini` contents, autostart entry, release CI | Packaging and defaults |
