# Third-party notices

Elite's own code is licensed under the Apache License 2.0 (see `LICENSE`).

The Elite packages contain Elite's own code and nothing else. The ten extensions
that Elite sets up reach your PC separately, each under its own license: Dino's six
as packages of their own, and the four below from extensions.gnome.org, exactly as
their authors publish them there. Elite's code never imports theirs: it only talks
to them through GNOME Shell's D-Bus API and GSettings.

This repository does hold copies of all ten, in `vendor/<id>/`, for Elite's own
checks and tests. They are not in any Elite package since 0.2.0. Each copy has its
project's own license file, and is one upstream commit, recorded in
`modules/<id>/module.json` (`upstream.ref`). `python3 tools/vendor.py audit` checks
each copy against its project again.

Thank you to the authors and contributors of these projects.

| Extension | Authors | License | Upstream | Copy in `vendor/` |
|---|---|---|---|---|
| Dash to Panel | Jason DeRose (@jderose9), Charles Gagnon (@charlesg99) and contributors | GPL-2.0-or-later (`vendor/dash-to-panel/COPYING`) | https://github.com/home-sweet-gnome/dash-to-panel | v74 |
| Just Perfection | Javad Rahmatzadeh (@jrahmatzadeh) and contributors | GPL-3.0-only (`vendor/just-perfection/LICENSE`) | https://gitlab.gnome.org/jrahmatzadeh/just-perfection | 38.0 |
| Extension List | tuberry (@tuberry) | GPL-3.0-or-later (`vendor/extension-list/<major>/LICENSE.md`); translations and docs CC-BY-SA-4.0 per upstream `REUSE.toml` | https://github.com/tuberry/extension-list | 50.2 (GNOME 50), 51.1 (GNOME 51) |
| Deja Window | ihpled (@ihpled) and contributors | GPL-3.0 (`vendor/deja-window/LICENSE`) | https://github.com/ihpled/deja-window | commit e21a9b7 |

Upstream credits carried along with the code:

- Dash to Panel builds on Dash to Dock (micheleg), ZorinOS Taskbar, Frippery
  Move Clock by R M Yorston, gnome-shell-extension-bottompanel (Thoma5) and
  StatusAreaHorizontalSpacing; its full contributor list is in
  `vendor/dash-to-panel/README.md`. `src/desktopIconsIntegration.js` carries
  its own permissive notice.
- Extension List bundles gnome-shell-sass (`vendor/extension-list/*/res/style/gnome-shell-sass/COPYING`)
  and credits gnome-shell-extension-extensions (petres) for the idea.

What the copies leave out: git and CI metadata, nested `.gitignore` files,
generated binaries (`gschemas.compiled`, `*.gresource`, `*.mo`), Dash to Panel's
design and screenshot media under `media/` (except the logo SVG the extension
uses), and Deja Window's store-listing logo `src/icons/deja-window.png`.

What Elite changes: nothing in the extensions people get, and nothing in the
copies. One patch is kept for the tests that build a copy
(`modules/deja-window/patches/0001-fit-restore-to-work-area.patch`, under Deja
Window's license): it keeps a restored window inside its monitor's work area.
**It is not in the Deja Window that people get.** Only Elite 0.1.0 to 0.1.6 shipped it.

## Code built into Dino's own modules

These parts are in the modules' own packages, not in Elite's. They are listed here
because `vendor/` holds their source too.

- Wheelguard's service (`/usr/libexec/wheelguard-daemon`, a Rust program since
  Wheelguard 1.15) is linked with the Rust `libc` crate 0.2.191 by The Rust
  Project Developers, MIT OR Apache-2.0
  (`vendor/wheelguard/rust/vendor/libc/LICENSE-MIT`, `LICENSE-APACHE`),
  vendored by Wheelguard and built offline from that copy.
- SoundMix's engine (`/usr/bin/soundmixd`) and mixer window (`/usr/bin/soundmix-mixer`)
  are built from the Rust crates named in SoundMix's
  `Cargo.lock`, vendored in `vendor/soundmix/cargo-vendor/` (one folder per crate,
  each with its own license files) and built offline from that copy. All are under
  permissive licenses: MIT, Apache-2.0 (some with the LLVM exception), Unlicense,
  Zlib and Unicode-3.0, most as "MIT OR Apache-2.0". The mixer window links the
  system's Qt 6 (LGPL-3.0-only) dynamically, through cxx-qt.

## Where to get the source

- **Elite:** this repository, at the release's tag.
- **Each of Dino's six modules:** its own repository, at its release's tag.
- **The four above:** their upstream projects, linked in the table.
- **Elite 0.1.0 to 0.1.6**, which carried the extensions themselves: this repository at
  that release's tag, with each extension's source in `vendor/<id>/` and Elite's patch, if
  any, in `modules/<id>/patches/`.
