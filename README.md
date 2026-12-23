<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/media/hero-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/media/hero-phone-light.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/hero-dark.webp">
  <img src="docs/media/hero-light.webp" width="100%" alt="Elite: ten GNOME extensions, one beautiful app. The Elite app's overview page beside the ten module icons.">
</picture>

<p align="center">
  <b>Ten GNOME extensions, set up and working together, with one app to run them all.</b><br>
  For Fedora 45, Ubuntu 26.10 and Arch with GNOME 51 or newer.
</p>

<p align="center">
  <a href="https://github.com/djshiye/Elite/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/djshiye/Elite?label=release&color=3584e4"></a>
  <a href="docs/SIGNING.md"><img alt="Packages signed with Dino's key" src="https://img.shields.io/badge/packages-signed-2ec27e"></a>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-8645d6"></a>
</p>

## Install

Open a terminal and run:

```sh
curl -fsSLO https://raw.githubusercontent.com/djshiye/Elite/main/install.sh
sh install.sh
```

Then **log out and back in** while you are online. GNOME asks you to confirm four extensions: press
**Install** each time. Elite does the rest, already set up.

Elite is a harness: Fedora Glass, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard are packages
of their own, each from its own signed repository, and installing Elite installs all six (and from
then on `dnf`, `apt` or `pacman` updates each on its own). Dash to Panel, Just Perfection, Extension
List and Deja Window come from extensions.gnome.org, which Elite sets up for you at your first login.
The script adds those signed repositories to your package manager and installs from them, so your
normal system update keeps everything current. It trusts the signing key only if its
fingerprint is exactly `D49A 3081 6825 7FDB F9D5 AE14 BD1A C1C6 F56A 7252`.
Prefer to type each step? See [all the ways to install](docs/INSTALL.md). Something not right? See
[Troubleshooting](docs/TROUBLESHOOTING.md).

## See it in action

<img src="docs/media/elite-demo.webp" width="100%" alt="Elite demo: the Elite app on a GNOME desktop, taking over existing extensions, changing a Fedora Glass setting live, turning Dash to Panel off and on, searching all settings, switching to light mode, and the Updates page.">

<p align="center"><a href="docs/media/elite-demo.mp4">Download the full 40-second demo (MP4, 4.4 MB)</a></p>

## What's inside

- <img src="docs/media/icons/fedora-glass.png" width="20" height="20" alt="">&nbsp; [**Fedora Glass**](https://github.com/djshiye/fedora-glass): Real glass across the whole desktop, from the panel and menus to windows, the overview and the lock screen.
- <img src="docs/media/icons/just-perfection.png" width="20" height="20" alt="">&nbsp; [**Just Perfection**](https://gitlab.gnome.org/jrahmatzadeh/just-perfection): Tweaks and hides parts of GNOME Shell you don't want.
- <img src="docs/media/icons/dash-to-panel.png" width="20" height="20" alt="">&nbsp; [**Dash to Panel**](https://github.com/home-sweet-gnome/dash-to-panel): Merges the dash and top bar into one taskbar.
- <img src="docs/media/icons/spawn.png" width="20" height="20" alt="">&nbsp; [**Spawn**](https://github.com/djshiye/spawn): A fast, tidy app menu with search. Brings your ArcMenu setup over in one click.
- <img src="docs/media/icons/trayicons.png" width="20" height="20" alt="">&nbsp; [**Tray Icons**](https://github.com/djshiye/trayicons): App and legacy tray icons in the top bar, with hide, reorder and an overflow drawer.
- <img src="docs/media/icons/clipperino.png" width="20" height="20" alt="">&nbsp; [**Clipperino**](https://github.com/djshiye/clipperino): Clipboard history in the shell. <kbd>Super</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> to search and paste.
- <img src="docs/media/icons/deja-window.png" width="20" height="20" alt="">&nbsp; [**Deja Window**](https://github.com/ihpled/deja-window): Remembers each window's size, place and workspace, and puts it back.
- <img src="docs/media/icons/wheelguard.png" width="20" height="20" alt="">&nbsp; [**Wheelguard**](https://github.com/djshiye/wheelguard): Stops stray scroll-wheel ticks and tunes gaming mice (DPI, polling rate, battery).
- <img src="docs/media/icons/extension-list.png" width="20" height="20" alt="">&nbsp; [**Extension List**](https://github.com/tuberry/extension-list): Turn GNOME extensions on and off from the top bar.
- <img src="docs/media/icons/soundmix.png" width="20" height="20" alt="">&nbsp; [**SoundMix**](https://github.com/djshiye/SoundMix): A volume slider, mute button and live level meter for every app that plays sound, right in the top bar. <kbd>Super</kbd>+<kbd>Shift</kbd>+<kbd>A</kbd> opens it. Needs GNOME 51 (Fedora 45, Ubuntu 26.10, Arch).

## One app for all of it

### Every setting, in plain words

Each module gets its own page with a live preview, its settings in everyday language, and a
way back to Elite's defaults. The full settings window is one click away.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/media/fedora-glass-phone-dark.png">
  <source media="(max-width: 600px)" srcset="docs/media/fedora-glass-phone-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/fedora-glass-dark.png">
  <img src="docs/media/fedora-glass-light.png" width="100%" alt="The Fedora Glass page: a preview of the glass panel and quick settings, then the Style and Frost settings.">
</picture>

### See it before you set it

Previews redraw as you change things, at real size, like this Dash to Panel taskbar.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/dash-to-panel-dark.png">
  <img src="docs/media/dash-to-panel-light.png" width="100%" alt="The Dash to Panel page: a real-size preview of the taskbar, then Position, Size and Panel on every screen.">
</picture>

### Search them all at once

Type a word and find the setting, whichever extension it lives in.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/media/search-phone-dark.png">
  <source media="(max-width: 600px)" srcset="docs/media/search-phone-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/search-dark.png">
  <img src="docs/media/search-light.png" width="100%" alt="Searching for panel: results from Fedora Glass and Just Perfection, each with its switch or control right there.">
</picture>

### Always up to date, and easy to undo

Each module updates by itself, as soon as it has a new release, with the rest of your system.
**What's new** shows the release notes first. Elite keeps your settings before every update, so
**Restore points…** in the app's menu can take you back to them.

An update turned out bad? **Go back** on the Updates page brings the version you had, and the bad one is
skipped until a newer one is out.

If something isn't right, **Check and repair…** finds what is missing, clashing or stopped, and fixes it
with one button. In a terminal, that is `elite repair`.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/media/updates-phone-dark.png">
  <source media="(max-width: 600px)" srcset="docs/media/updates-phone-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/updates-dark.png">
  <img src="docs/media/updates-light.png" width="100%" alt="The Updates page: Elite 0.1.0 is up to date, with the version of each module it includes.">
</picture>

### Take your setup to your other computers

**Save your setup…** in the app's menu puts every setting you changed, and which modules are on,
in one small file. Open it with **Load a setup…** on your other Fedora, Ubuntu or Arch desktop:
Elite shows what will change before it changes anything, and Undo puts it all back.

Or keep them all the same from then on. **Keep your computers the same…** asks for a folder you
already sync, with Nextcloud, Syncthing, Dropbox or anything else. Pick it on each computer, and
a setting you change on one changes on the others, even while Elite is closed. There is no account
and no server of Elite's: the folder is yours, and it holds your Elite settings and nothing else.
New menu commands from another computer wait until you say yes.

## Already using some of these?

Your settings stay, and so does your choice of what is on or off. Elite never leaves two copies of the
same extension: Dash to Panel, Just Perfection, Extension List and Deja Window keep running from the
copy you have. If Spawn, Tray Icons, Clipperino, SoundMix or Wheelguard's extension was in your home
folder, Elite moves that copy aside for the packaged one, tells you once, and can put it back from the
app at any time.

It also turns off the extensions these ones replace: ArcMenu (for Spawn), AppIndicator (for
Tray Icons), Blur my Shell (for Fedora Glass), Ubuntu Dock and Dash to Dock (for Dash to Panel)
and Clipboard Indicator (for Clipperino). Turning one back on is your call.

## Out of the box

Elite starts with Dino's own settings for every module, so your desktop looks finished on the
first login. Changed something and want it back? Each page has **Back to Elite defaults**.
[How the defaults work](docs/DEFAULTS.md).

That includes the login screen: the first install turns on Fedora Glass's glass login screen. If it has
any trouble it goes back to GNOME's own by itself, and you can turn it off in the Fedora Glass app.

## Signed, end to end

Elite and the six modules with packages of their own are signed with Dino's key, on Dino's own PC. The
key is never on GitHub, and every signature is checked again before anything is published.
[How the signing works](docs/SIGNING.md). The other four come from extensions.gnome.org, which reviews
what it publishes.

## Remove

First let Elite turn its extensions off, and the ones they replaced back on. Then use your package
manager, as for any other app:

```sh
elite setup --undo
sudo dnf remove elite fedora-glass trayicons soundmix clipperino spawn wheelguard        # Fedora
sudo apt remove elite fedora-glass trayicons soundmix clipperino spawn wheelguard        # Ubuntu
sudo pacman -R elite fedora-glass trayicons soundmix clipperino spawn wheelguard         # Arch
```

Removing `elite` alone also works if you want to keep the module packages. Your own settings are
kept. Log out and back in to finish. Dash to Panel, Just Perfection, Extension List and Deja Window stay
installed, turned off: remove them in GNOME's Extensions app. `sh install.sh --remove` removes the same
packages and, on Arch, also takes their repositories out of `/etc/pacman.conf`.

## Help and news

- [Troubleshooting](docs/TROUBLESHOOTING.md): the usual problems, and the way out of each.
- [Report a problem or suggest something](https://github.com/djshiye/Elite/issues/new/choose).
- [What changed in each version](CHANGELOG.md).
- Found a security problem? Please [report it in private](SECURITY.md).

Elite is in English only for now.

## Credits

Elite sets up these extensions as their authors release them, each under its own license. Thank
you to their authors.

- [Dash to Panel](https://github.com/home-sweet-gnome/dash-to-panel) by Jason DeRose, Charles Gagnon and contributors (GPL-2.0-or-later)
- [Just Perfection](https://gitlab.gnome.org/jrahmatzadeh/just-perfection) by Javad Rahmatzadeh and contributors (GPL-3.0-only)
- [Extension List](https://github.com/tuberry/extension-list) by tuberry (GPL-3.0-or-later)
- [Deja Window](https://github.com/ihpled/deja-window) by ihpled and contributors (GPL-3.0)
- [Fedora Glass](https://github.com/djshiye/fedora-glass) (MIT, with some parts under other licenses), [Spawn](https://github.com/djshiye/spawn) (GPL-2.0-or-later), [Tray Icons](https://github.com/djshiye/trayicons) (GPL-2.0-or-later), [Clipperino](https://github.com/djshiye/clipperino) (MIT), [Wheelguard](https://github.com/djshiye/wheelguard) (MIT) and [SoundMix](https://github.com/djshiye/SoundMix) (Apache-2.0) by Dino

Full details are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Elite's own code is
under the [Apache License 2.0](LICENSE).
