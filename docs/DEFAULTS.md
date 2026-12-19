# Elite's out-of-box settings

Each module's settings live in `modules/<id>/defaults.ini` (GNOME settings, in `dconf dump`
format) and `modules/<id>/defaults/*.json` (Fedora Glass and Wheelguard's own files). They are
Dino's real settings, taken from their desktop.

## Refresh them from your desktop

1. On your desktop, run this one line. It only reads settings and writes one file in your home
   folder:

   ```sh
   { dconf dump /org/gnome/shell/extensions/; echo '### enabled'; gsettings get org.gnome.shell enabled-extensions; echo '### wheelguard'; cat ~/.config/wheelguard/config.json; echo '### glass'; cat ~/.config/liquid-glass/settings.json; } > ~/elite-defaults.txt 2>&1
   ```

2. In this repository: `python3 -I tools/import-defaults.py ~/elite-defaults.txt`

The import keeps preferences only. This repository is public, so it drops anything that
records what you did: Deja Window's window titles and positions, Spawn's list of apps it has
seen, Tray Icons' list of icons it has seen, version stamps and "last page opened" keys. Other
extensions' sections (ArcMenu, Blur my Shell, AppIndicator...) are left out too, because Elite
replaces them. The lists are at the top of `tools/import-defaults.py`, and a unit test fails if
a dropped key ever reaches `modules/`.

## How they are installed

* GNOME settings become **defaults** through `/usr/share/glib-2.0/schemas/90_elite.gschema.override`,
  made at build time by `packaging/make-override.py`. It covers only Dino's own modules, whose packages
  install their schemas system-wide; the four third-party extensions' schemas are per user, so `elite setup`
  writes their defaults per user. The user's own values always win, and
  "Reset" returns to Elite's value. Keys an extension no longer has are left out with a note
  in the build log; `glib-compile-schemas --strict` checks every value's type.
* Spawn's folders use relocatable settings that an override cannot reach, so `elite setup`
  writes them at first login, only where the user has none (`core/elite/defaults.py`).
* The JSON files are copied into `~/.config` at first login, only where the user has none.
