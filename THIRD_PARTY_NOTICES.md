# Third-party notices

Elite's own code is licensed under the Apache License 2.0 (see `LICENSE`).

Elite also ships the GNOME Shell extensions below, unmodified, from their
upstream projects. Each one stays a separate program under its own license,
and Elite's code never imports theirs: it only talks to them through GNOME
Shell's D-Bus API and GSettings. Their complete source is in `vendor/<id>/`,
with each project's own license file. Exactly which upstream commit each copy
comes from is recorded in `modules/<id>/module.json` (`upstream.ref`) and can
be re-checked with `python3 tools/vendor.py audit`.

Thank you to the authors and contributors of these projects.

| Extension | Authors | License | Upstream | Pinned at |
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

What Elite leaves out of the vendored copies: git and CI metadata, nested
`.gitignore` files, generated binaries that the build recreates
(`gschemas.compiled`, `*.gresource`, `*.mo`), Dash to Panel's design and
screenshot media under `media/` (except the logo SVG the extension uses), and
Deja Window's store-listing logo `src/icons/deja-window.png`. None of these
are needed to build or run the extensions.

What Elite changes: the vendored copies stay exactly as upstream ships them.
Where Elite needs a fix that upstream does not have yet, the change is a patch
in `modules/<id>/patches/`, under that extension's license, applied to the
built copy and offered upstream. Current patches:

- Deja Window, `modules/deja-window/patches/0001-fit-restore-to-work-area.patch`
  (2026-12-11): a restored window is shrunk and moved to fit inside the
  current monitor's work area.

## Code built into Dino's own modules

- Wheelguard's service (`/usr/libexec/wheelguard-daemon`, a Rust program since
  Wheelguard 1.15) is linked with the Rust `libc` crate 0.2.191 by The Rust
  Project Developers, MIT OR Apache-2.0
  (`vendor/wheelguard/rust/vendor/libc/LICENSE-MIT`, `LICENSE-APACHE`),
  vendored by Wheelguard and built offline from that copy.
- SoundMix's engine (`/usr/bin/soundmixd`) and mixer window (`/usr/bin/soundmix-mixer`),
  in the GNOME 51 packages only, are built from the Rust crates named in SoundMix's
  `Cargo.lock`, vendored in `vendor/soundmix/cargo-vendor/` (one folder per crate,
  each with its own license files) and built offline from that copy. All are under
  permissive licenses: MIT, Apache-2.0 (some with the LLVM exception), Unlicense,
  Zlib and Unicode-3.0, most as "MIT OR Apache-2.0". The mixer window links the
  system's Qt 6 (LGPL-3.0-only) dynamically, through cxx-qt.

## Written offer / where to get the source

Every Elite package is built from this repository. The corresponding source
for each extension above is the matching `vendor/<id>/` directory at the
release tag the package was built from, and the upstream project at the
commit recorded in `modules/<id>/module.json`.
