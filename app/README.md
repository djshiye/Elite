# Elite app

The control app for Elite: one window to turn each module on or off, change its
settings, go back to your Elite setup, and install updates.

![Overview](docs/overview.png)

## What it does

- **Overview**: how many modules are on, whether an update is ready, how many settings
  you changed since setup, and a card with an on/off switch for every module.
- **A page per module**: its switch and status, a link to the module's own full settings
  window, *Back to Elite defaults* (with undo), and every setting of the module as a native
  row: switches, number fields, sliders, drop-downs, colour pickers and list editors, with
  search. A small undo arrow on a row puts that one setting back.
- **Updates**: asks the `elite` command what's new and installs the whole bundle through
  the system's package manager (on Arch it shows the command to run instead).

Changes apply at once, as in GNOME Settings. Changes made elsewhere (a module's own
settings window, `gsettings`, the module's app) show up here right away too.

## How it works

| Piece | Where |
|---|---|
| Core library | When `elite` (from `/usr/share/elite/lib`, or `core/` in a checkout) can be imported, the module list, on/off, opening a module's own settings and updates all go through it (`backends/core.py`). The rows below are the fallback without it. |
| Which modules exist | the harness's manifests: `/usr/share/elite/registry.json`, or `modules/<id>/module.json` in a checkout (see `elite_app/registry.py`) |
| On and off | GNOME Shell's own `org.gnome.Shell.Extensions` D-Bus service, falling back to the `enabled-extensions` / `disabled-extensions` keys; user services with `systemctl --user` (`backends/shell.py`) |
| Extension settings | the extension's GSettings schema, read live, so every key keeps its real type, range and choices. Elite's defaults are schema overrides, so "changed" means "has a user value" and Reset brings back the Elite default (`backends/store.py`) |
| Fedora Glass and Wheelguard settings | their JSON config files, written atomically, keeping keys the app doesn't know, under Fedora Glass's own lock; Fedora Glass is re-applied after a change |
| Look of each module (colour, icon, grouping, hidden internal keys) | `elite_app/data/presentation.json` |
| Updates | `elite.updates.check()` / `apply()` in the background (PackageKit; on Arch, the pacman command); without the library, `elite update --check --json` (`backends/updates.py`) |

The app never downloads or runs anything on its own: no shell, no free-form commands
from manifests, and file paths in its own config must stay inside the home folder.

## Run it from a checkout

Needs Python 3.11+, GTK 4.14+ and libadwaita 1.5+ (GNOME 46 or newer):

```sh
./elite-app
```

Demo mode shows the real interface on stand-in data, without touching the desktop:

```sh
ELITE_DEMO=1 ELITE_SCHEMA_DIR=<folder with compiled extension schemas> ./elite-app
```

## Install layout (for packaging)

`python3 app/install.py DESTDIR [PREFIX]` (or `install(destdir, prefix)` from `tools/install.py`) puts these in place:

| From | To |
|---|---|
| `elite_app/` | `/usr/share/elite/app/elite_app/` |
| `elite-app` | `/usr/bin/elite-app` |
| `data/io.github.djshiye.Elite.desktop` | `/usr/share/applications/` |
| `data/io.github.djshiye.Elite.metainfo.xml` | `/usr/share/metainfo/` |
| `data/icons/hicolor/scalable/apps/io.github.djshiye.Elite.svg` | `/usr/share/icons/hicolor/scalable/apps/` |

Runtime dependencies: `python3-gobject` (Fedora) / `python3-gi` (Ubuntu) / `python-gobject`
(Arch), `gtk4`, `libadwaita` and their GObject introspection data.

## Tests and screenshots

```sh
python3 -m pytest -q tests
ELITE_SCHEMA_DIR=<compiled schemas> xvfb-run -a python3 tools/screenshot.py shots [--dark]
```
