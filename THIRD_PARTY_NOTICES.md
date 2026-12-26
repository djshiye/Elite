# Third-party notices

Elite's own code is licensed under the Apache License 2.0 (see `LICENSE`).

The Elite packages contain Elite's own code and nothing else. The seven extensions
that Elite sets up reach your PC as packages of their own, each under its own license.
Elite's code never imports theirs: it only talks to them through GNOME Shell's D-Bus
API and GSettings.

This repository does hold copies of all seven, in `vendor/<id>/`, for Elite's own
checks and tests. They are not in any Elite package since 0.2.0. Each copy has its
project's own license file, and is one upstream commit, recorded in
`modules/<id>/module.json` (`upstream.ref`). `python3 tools/vendor.py audit` checks
each copy against its project again.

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
- **Each of the seven modules:** its own repository, at its release's tag
  ([the list](docs/modules/own-extensions.md)).
- **Elite 0.1.0 to 0.1.6**, which carried the extensions themselves: this repository at
  that release's tag, with each extension's source in `vendor/<id>/` and Elite's patch, if
  any, in `modules/<id>/patches/`.

## Extensions that Elite had before

Until Everbar, Elite also set up four extensions of other authors, from extensions.gnome.org and unchanged. Elite
0.1.0 to 0.1.6 carried them in its package, Deja Window with a small patch. Thank you to their authors:

- [Dash to Panel](https://github.com/home-sweet-gnome/dash-to-panel) by Jason DeRose, Charles Gagnon and contributors (GPL-2.0-or-later)
- [Just Perfection](https://gitlab.gnome.org/jrahmatzadeh/just-perfection) by Javad Rahmatzadeh and contributors (GPL-3.0-only)
- [Extension List](https://github.com/tuberry/extension-list) by tuberry (GPL-3.0-or-later)
- [Deja Window](https://github.com/ihpled/deja-window) by ihpled and contributors (GPL-3.0)
