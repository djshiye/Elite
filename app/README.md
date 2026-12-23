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
- **Your setup in a file**: *Save your setup…* in the main menu writes every setting you
  changed in Elite, and which modules are on, to one small `.elite` file. *Load a setup…* on
  another computer (Fedora, Ubuntu or Arch) shows what the file will change, module by module,
  and makes that Elite match it; Undo puts it back. GNOME's own file chooser picks the
  file. The file is checked whole before anything is written (each value against its setting's
  type, range and choices). Commands it would add to Dash to Panel's or Spawn's menus are listed first,
  each one whole and with what is invisible in it written out; a file that adds more than fit in such a
  list isn't loaded. Settings that hold history (apps seen, window titles, the monitor's serial number)
  never go into a file. While Fedora Glass is on, the colours and shapes it gives Dash to Panel and Spawn
  don't come from the file: each computer's Fedora Glass works out its own, from its style and accent, and
  the sheet says so. Undo brings back everything as it was, your own colours too. The setup as it was
  before a load is also kept in `~/.local/state/elite/setups/`.
- **The same setup on every computer**: *Keep your computers the same…* asks for a folder you
  already sync. Each computer writes one small file of its own in it and reads the others'; the
  newest change of each setting wins, whatever their clocks say. The first time, you choose whose
  setup they share, and the sheet shows what that changes here. What came in is said in one line
  with Undo, new commands for the menus of Dash to Panel and Spawn wait for your yes, and a computer
  whose settings are suddenly gone asks before the others follow it. While Fedora Glass is on, each
  computer works out its own colours for the panel and the menu, as with a setup file. Any module can
  stay out of it.
- **Updates**: shows what is new for Elite and for each module, and installs it through the
  system's package manager (on Arch it shows the command to run instead). A module that was
  updated in the last two weeks can go back to the version it had; a module's own page offers it any time.

Changes apply at once, as in GNOME Settings. Changes made elsewhere (a module's own
settings window, `gsettings`, the module's app) show up here right away too.

## How it works

| Piece | Where |
|---|---|
| Core library | When `elite` (from `/usr/share/elite/lib`, or `core/` in a checkout) can be imported, the module list, on/off, opening a module's own settings and updates all go through it (`backends/core.py`). The rows below are the fallback without it. |
| Which modules exist | the harness's manifests: `/usr/share/elite/registry.json`, or `modules/<id>/module.json` in a checkout (see `elite_app/registry.py`) |
| On and off | GNOME Shell's own `org.gnome.Shell.Extensions` D-Bus service, falling back to the `enabled-extensions` / `disabled-extensions` keys; user services with `systemctl --user` (`backends/shell.py`) |
| Extension settings | the extension's GSettings schema, read live, so every key keeps its real type, range and choices. For Dino's own modules, Elite's defaults are schema overrides, so "changed" means "has a user value". For the four from extensions.gnome.org Elite's values are written per user, and "changed" means different from them. Reset brings back Elite's value either way (`backends/store.py`) |
| Fedora Glass and Wheelguard settings | their JSON config files, written atomically, keeping keys the app doesn't know, under Fedora Glass's own lock (`backends/store.py`) |
| Fedora Glass's own command | `fedora-glass apply` puts a change on the desktop (`backends/applier.py`). It also turns Fedora Glass on, so a change made while it is off waits (noted in `~/.local/state/elite/`) and is put on once it is on. And it writes its colours and shapes into Dash to Panel and Spawn, so one runs at a time, and what has to come after it waits for its end: switching Fedora Glass off, your own colours and Undo's. What was done last counts, however quickly. Closing Elite right after a click finishes that first, without its window |
| Look of each module (colour, icon, grouping, hidden internal keys) | `elite_app/data/presentation.json` |
| Setup files | `bridge/setupfile.py` (the format and its checks), GNOME's file chooser through the desktop portal (`native/portal.py`); without a portal, setups are saved to and found in Documents |
| Restore points | `bridge/restorepoints.py`: a setup file in `~/.local/state/elite/restore-points/` before each update (the ten newest are kept), made by Update now and by `elite-app --restore-point` at login; going back is loading it, with Undo. While Fedora Glass is on it works out its colours and shapes again: the ones in the point may be for the light style, and the desktop dark by now |
| The same setup on every computer | `bridge/samesetup.py` decides what is newest and what waits for you (no files, no Qt), `bridge/samefolder.py` reads and writes the folder and is the step systemd runs while the app is closed (`elite-app --same-setup`, `elite-same-setup.path` and `.timer`), `bridge/following.py` looks while the app is open; both use `bridge/desk.py` to read and write the settings. A restore point is kept before the first change |
| Check and repair | `elite.repair` (also `elite repair`): `diagnose()` in the background after the app starts and after GNOME reports a change; nothing is fixed until the button is pressed |
| What's new | `bridge/whatsnew.py`: release notes from each project's own page on GitHub or GitLab, only when the person opens them, drawn as plain text |
| Updates | `elite.updates.check()` / `apply()` in the background (PackageKit; on Arch, the pacman command); without the library, `elite update --check --json` (`backends/updates.py`) |
| Undoing a module's update | `elite.undo` (also `elite undo`) does it. `bridge/undoing.py` keeps what can be undone and how the change under way goes: the question names both versions, and the core does exactly that, or nothing if another one is installed by then, and the app asks anew. Closing the window doesn't stop a change; a notification then says how it went |
| Screens | Qt Quick (`elite_app/qml/`), drawn by the app itself to follow GNOME's look: dark or light style, accent colour, text size, reduced motion, high contrast, button layout, and Fedora Glass's own colours and corner radius when it is on (`bridge/system.py`) |
| Bridge from Python to the screens | `bridge/store.py` (one object, `Elite.Native/EliteBridge`), with the settings rows in `bridge/modules.py` and wording from `data/presentation.json` over `data/presentation.generated.json` (made by `tools/presentation_pass.py` from the extensions' own sources) |
| Window | a frameless card with its own shadow; on Wayland the window geometry is set to the card, so GNOME tiles and snaps the card itself (`native/`) |
| One window | `Gio.Application`: a second launch, `gapplication` or a notification reaches the running app, which raises its window |
| Screen readers | pages are made ahead of time, out of sight; until a page is first shown, a screen reader hears nothing about it, so Orca isn't kept busy with thousands of updates and speaks the window and each key at once (`native/a11y.py`, only while accessibility is on) |

The app never downloads or runs anything on its own (the only thing it fetches itself is release
notes, as text, when What's new is opened): no shell, no free-form commands
from manifests, and file paths in its own config must stay inside the home folder. The
screens load code only from the app's own folder and Qt's: `QML_IMPORT_PATH`, plugin paths
and style switches in the environment are dropped, QML can't reach the network, and links
open only through the app (`elite_app/security.py`).

## Run it from a checkout

Needs Python 3.11+ with PyGObject and PySide6 6.10 or newer (Qt Quick, Qt Wayland):

```sh
./elite-app                  # --page=updates, --page=<module id> or --page=all:<module id> opens a page
```

Demo mode shows the real interface on stand-in data, without touching the desktop. It
takes its own bus name, so it never hands over to a running Elite:

```sh
ELITE_DEMO=1 GSETTINGS_SCHEMA_DIR=<schemas> ELITE_SCHEMA_DIR=<schemas> ./elite-app
```

`<schemas>` is a folder with `gschemas.compiled` for GNOME's desktop schemas
(`tests/fixtures/gnome-schemas`) and the extensions' schemas (`vendor/`); `ELITE_DEMO_SCHEME=light`
and `ELITE_DEMO_ACCENT=<name>` set the look. `ELITE_DEBUG=1` logs what the window and look
readers found.

## Install layout (for packaging)

`python3 app/install.py DESTDIR [PREFIX]` (or `install(destdir, prefix)` from `tools/install.py`) puts these in place:

| From | To |
|---|---|
| `elite_app/` | `/usr/share/elite/app/elite_app/` |
| `elite-app` | `/usr/bin/elite-app` |
| `data/io.github.djshiye.Elite.desktop` | `/usr/share/applications/` |
| `data/io.github.djshiye.Elite.service` (D-Bus activation, `Exec` set to the prefix) | `/usr/share/dbus-1/services/` |
| `data/io.github.djshiye.Elite.metainfo.xml` | `/usr/share/metainfo/` |
| `elite_app/qml/assets/io.github.djshiye.Elite.svg` | `/usr/share/icons/hicolor/scalable/apps/` |

Runtime dependencies: `python3-gobject` (Fedora) / `python3-gi` (Ubuntu) / `python-gobject`
(Arch), PySide6 6.10 or newer with Qt Quick, Qt Quick Shapes and Effects, Qt's Wayland
client plugins and SVG image plugin, and the Adwaita Sans font. (The packages also need `gtk4` and
`libadwaita`, for the modules' own settings windows.)

## Tests and screenshots

```sh
python3 -m pytest -q tests        # includes starting the app and opening every page with no Qt warning
GSETTINGS_SCHEMA_DIR=<schemas> ELITE_SCHEMA_DIR=<schemas> \
    xvfb-run -a -s "-screen 0 2560x1600x24" python3 -I tools/screenshot.py shots [--light] [--accent=NAME]
```

Xvfb needs Mesa's OpenGL for the effects (Qt's offscreen platform has none).
