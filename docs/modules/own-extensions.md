# Dino's own extensions in Elite

All of Elite's seven modules come from Dino's own repositories. Each one is developed and released there, as a
signed package of its own that Elite's package depends on. To change one of these extensions, change it
there: its next release reaches people without a new Elite ([AUTO-UPDATES.md](../AUTO-UPDATES.md)).

This repository also keeps a copy of each under `vendor/<id>/`, at the commit in `modules/<id>/module.json`. The
copies are for Elite's checks and are never shipped, so the versions below can be older than the ones people
have. Never edit `vendor/` by hand: CI compares it with its hash.

| Module | Upstream | Copy in `vendor/` | What it is | License |
|---|---|---|---|---|
| Everglass | [djshiye/fedora-glass](https://github.com/djshiye/fedora-glass) | 1.7.15 (main, 0c4f080) | Python app (PySide6) + Shell extension + GDM login extension + GTK/Shell theme | MIT, Apache-2.0, GPL-3.0, GPL-2.0, CC-BY-SA-4.0 |
| Spawn | [djshiye/spawn](https://github.com/djshiye/spawn) | 1.8.0 (main, eeff2b9) | Shell extension, TypeScript | GPL-2.0-or-later |
| Tray Icons | [djshiye/trayicons](https://github.com/djshiye/trayicons) | 1.4 (main, 42bb4c2) | Shell extension, GJS | GPL-2.0-or-later |
| Clipperino | [djshiye/clipperino](https://github.com/djshiye/clipperino) | 2.0.3 | Shell extension, GJS | MIT |
| Wheelguard | [djshiye/wheelguard](https://github.com/djshiye/wheelguard) | 1.15.0 (main, 2090a5e) | Python app (PySide6) + user service + udev rules + polkit helper + panel extension | MIT |
| Everbar | [djshiye/Everbar](https://github.com/djshiye/Everbar) | 1.0.1 (main, 510757a) | Shell extension, GJS | GPL-2.0-or-later |
| SoundMix | [djshiye/SoundMix](https://github.com/djshiye/SoundMix) | 0.1.1 (main, 70c7ed0) | Shell extension, GJS + audio engine, Rust + mixer window, Rust and Qt 6/QML | Apache-2.0 (its Rust crates: their own licences) |

## GNOME versions

Elite supports GNOME 51. All seven run on it. (Support for GNOME 50 ended on 19 December 2026.)

## What each one is made of

Each module's own package installs these. (`build` and `install` are the steps in `modules/<id>/recipe.py`, which
`tools/vendor.py build` still runs on the copies for tests.)

| Module | `build` (extension tree) | `install` (system files) | Settings live in |
|---|---|---|---|
| Everglass | nothing: the app installs its extension per user when it applies the look (`fedora-glass apply`, run once by `elite setup`) | Everglass's own `packaging/install-tree.sh`: app under /usr/share/fedora-glass, launchers, polkit policy, login-screen helpers, user and system units, cursor themes | `~/.config/liquid-glass/settings.json` |
| Spawn | Spawn's release build (`build/`, compiled when synced, so packaging is offline) | none | GSettings `org.gnome.shell.extensions.spawn` |
| Tray Icons | `trayicons@djshiye.github.io/` as is | none | GSettings `org.gnome.shell.extensions.trayicons` |
| Clipperino | `extension/` as is | app icon | GSettings `org.gnome.shell.extensions.clipperino` |
| Wheelguard | `build-aux/gnome-extension/` | same files as its RPM: app under /usr/share/wheelguard, launchers, daemon, user service + preset, udev rules, polkit helper, desktop files, autostart | `~/.config/wheelguard/config.json` |
| Everbar | its own build script (`tools/build.sh`), which also writes the sizes in its stylesheet | none | GSettings `org.gnome.shell.extensions.everbar` and one schema for each part |
| SoundMix | `extension/soundmix@djshiye.github.io/` | same files as its own package: `soundmixd` (engine) and `soundmix-mixer` (window), built offline from the crates vendored in `cargo-vendor/`; its D-Bus activation file and systemd user unit (started on demand, never at boot); desktop file and icon. Not its first-login switch-on: `elite setup` does that | GSettings `org.gnome.shell.extensions.soundmix` |

The packages install their schemas in the system schemas folder, not inside the extension's, so Elite's defaults
override applies. Each package brings its own repository file, so it updates on its own.

## What they replace

Elite turns these off while the module is on (`replaces` in module.json):

- Spawn replaces ArcMenu (`arcmenu@arcmenu.com`). Spawn imports an ArcMenu setup in one click.
- Tray Icons replaces AppIndicator support (`appindicatorsupport@rgcjonas.gmail.com`,
  `ubuntu-appindicators@ubuntu.com`). Both serve the same tray D-Bus name, so only one may run.
- Everglass replaces Blur my Shell (`blur-my-shell@aunetx`). Both draw blur behind the
  panel and popups.
- Everbar replaces Dash to Panel, Just Perfection, Deja Window, Extension List, Ubuntu Dock, Dash to Dock and App Icons
  Taskbar. It brings over the settings of the first four ([ARCHITECTURE.md](../ARCHITECTURE.md), section 5).
- Clipperino replaces Clipboard Indicator (`clipboard-indicator@tudmotu.com`). Both want
  Super+Shift+V and both record the clipboard.

## Known interactions

- Everglass styles Everbar (from Everglass 2.0.1), Spawn, Tray Icons and Wheelguard's popups. Order does not matter: it
  follows them as they turn on and off.
- Tray Icons and Spawn pass clicks between Spawn's menu and the tray.
- Spawn finds Everbar under its new name from Spawn 1.10.1, so Elite needs that one.
- Tray Icons keeps the place of each icon by name. The hand-over gives Everbar's extension menu the place that Extension
  List had.
- Spawn's Super key handling is in memory only: it never writes mutter's `overlay-key`.
- Clipperino's default shortcut is Super+Shift+V, which no GNOME default uses. SoundMix shipped the
  same one for its popup until 0.1.1; its default is now Super+Shift+A, which Elite also sets
  (`modules/soundmix/defaults.ini`). A shortcut change takes effect at the next login.
- SoundMix's engine needs an audio server that speaks the PulseAudio protocol (PipeWire's or
  PulseAudio). Its own package asks for one, and for the QML modules its mixer window loads.
- Wheelguard needs its udev rules active before a mouse is seen: unplug and replug the mouse,
  or log out and in, after the first install.
- Everglass needs `gnome-shell-extension-user-theme` (or the distro's name for it) and
  PySide6; Wheelguard needs PySide6 and python-evdev. Their own packages ask for them.

## The copies and their tool

`tools/vendor.py` pins, checks, refreshes and builds the copies:

```sh
python3 tools/vendor.py list                 # what is pinned where
python3 tools/vendor.py verify               # offline: the copies match their pins
python3 tools/vendor.py check-updates        # online: is there something newer?
python3 tools/vendor.py audit                # online: download each pinned commit again and compare
python3 tools/vendor.py sync everbar         # refresh one
python3 tools/vendor.py build all --shell 51 --out build/   # installable <uuid>/ folders
```

`sync` fetches one commit over https from an allowlisted host, checks its id, refuses symlinks, copies the files and
writes the new pin. If the license file changed, it stops until a person has read it (`--accept-license-change`).

Each pin is a full commit id plus hashes of the copied tree and the license file
(`tools/vendor.py sync <id>`, `verify`, `audit`). Spawn's sync runs its release build
(`prepare()` in its recipe, npm with install scripts off) and vendors only the compiled
extension. SoundMix's sync runs `cargo vendor --locked`, which checks every crate against the
checksum in SoundMix's Cargo.lock and puts them in `vendor/soundmix/cargo-vendor/`. A changed upstream license stops sync until a person accepts it.
