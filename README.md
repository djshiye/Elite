<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/media/hero-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/media/hero-phone-light.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/hero-dark.webp">
  <img src="docs/media/hero-light.webp" width="100%" alt="Elite: seven GNOME extensions, one beautiful app. The Elite app's overview page beside the seven module icons.">
</picture>

<p align="center">
  <b>Seven GNOME extensions, set up and working together, with one app to run them all.</b><br>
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

Then **log out and back in**. Elite does the rest, already set up.

Elite is a harness: Everglass, Everbar, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard are
packages of their own, each from its own signed repository, and installing Elite installs all seven
(and from then on `dnf`, `apt` or `pacman` updates each on its own).
The script adds those signed repositories to your package manager and installs from them, so your
normal system update keeps everything current. It trusts the signing key only if its
fingerprint is exactly `D49A 3081 6825 7FDB F9D5 AE14 BD1A C1C6 F56A 7252`.
Prefer to type each step? See [all the ways to install](docs/INSTALL.md). Something not right? See
[Troubleshooting](docs/TROUBLESHOOTING.md).

## See it in action

<img src="docs/media/elite-demo.webp" width="100%" alt="Elite demo: the Elite app on a GNOME desktop, changing an Everglass setting live, searching all settings, and switching to light mode.">

<p align="center"><a href="docs/media/elite-demo.mp4">Download the full 48-second demo (MP4, 5.1 MB)</a></p>

## What's inside

- <img src="docs/media/icons/fedora-glass.png" width="20" height="20" alt="">&nbsp; [**Everglass**](https://github.com/djshiye/fedora-glass): Real glass across the whole desktop, from the panel and menus to windows, the overview and the lock screen. It was called Fedora Glass before.
- <img src="docs/media/icons/everbar.png" width="20" height="20" alt="">&nbsp; [**Everbar**](https://github.com/djshiye/Everbar): One bar for your apps, windows and system menus, with live window previews. It also tweaks parts of GNOME Shell, puts each window back where you left it, and turns extensions on and off from the bar.
- <img src="docs/media/icons/spawn.png" width="20" height="20" alt="">&nbsp; [**Spawn**](https://github.com/djshiye/spawn): A fast, tidy app menu with search. Brings your ArcMenu setup over in one click.
- <img src="docs/media/icons/trayicons.png" width="20" height="20" alt="">&nbsp; [**Tray Icons**](https://github.com/djshiye/trayicons): App and legacy tray icons in the top bar, with hide, reorder and an overflow drawer.
- <img src="docs/media/icons/clipperino.png" width="20" height="20" alt="">&nbsp; [**Clipperino**](https://github.com/djshiye/clipperino): Clipboard history in the shell. <kbd>Super</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> to search and paste.
- <img src="docs/media/icons/wheelguard.png" width="20" height="20" alt="">&nbsp; [**Wheelguard**](https://github.com/djshiye/wheelguard): Stops stray scroll-wheel ticks and tunes gaming mice (DPI, polling rate, battery).
- <img src="docs/media/icons/soundmix.png" width="20" height="20" alt="">&nbsp; [**SoundMix**](https://github.com/djshiye/SoundMix): A volume slider, mute button and live level meter for every app that plays sound, right in the top bar. <kbd>Super</kbd>+<kbd>Shift</kbd>+<kbd>A</kbd> opens it. Needs GNOME 51 (Fedora 45, Ubuntu 26.10, Arch).

## One app for all of it

### Every setting, in plain words

Each module gets its own page with a live preview, its settings in everyday language, and a
way back to Elite's defaults. The full settings window is one click away.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/media/fedora-glass-phone-dark.png">
  <source media="(max-width: 600px)" srcset="docs/media/fedora-glass-phone-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/fedora-glass-dark.png">
  <img src="docs/media/fedora-glass-light.png" width="100%" alt="The Everglass page: its switch, and a preview of the glass panel and quick settings.">
</picture>

### See it before you set it

Previews redraw as you change things, at real size, like this Everbar taskbar.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/everbar-dark.png">
  <img src="docs/media/everbar-light.png" width="100%" alt="The Everbar page: a real-size preview of the taskbar, then its position on the screen.">
</picture>

### Search them all at once

Type a word and find the setting, whichever module it lives in.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/media/search-phone-dark.png">
  <source media="(max-width: 600px)" srcset="docs/media/search-phone-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/search-dark.png">
  <img src="docs/media/search-light.png" width="100%" alt="Searching for panel: Everbar itself, then its matching settings, each with its switch or control right there.">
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
  <img src="docs/media/updates-light.png" width="100%" alt="The Updates page: Elite is up to date, with the version of each module you have.">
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
same extension: if one of these was in your home folder, Elite moves that copy aside for the packaged
one, tells you once, and can put it back from the app at any time.

Everbar does the work of four extensions: Dash to Panel, Just Perfection, Deja Window and Extension List.
If an earlier Elite gave you these, the new one asks before it changes anything. Switch, and Everbar brings their settings
over, leaves off what you had off, and the old extensions are removed for good. Keep them, and everything stays as it is.

It also turns off the extensions these ones replace: ArcMenu (for Spawn), AppIndicator (for
Tray Icons), Blur my Shell (for Everglass), Ubuntu Dock and Dash to Dock (for Everbar)
and Clipboard Indicator (for Clipperino). Turning one back on is your call.

## Out of the box

Elite starts with Dino's own settings for every module, so your desktop looks finished on the
first login. Changed something and want it back? Each page has **Back to Elite defaults**.
[How the defaults work](docs/DEFAULTS.md).

That includes the login screen: the first install turns on Everglass's glass login screen. If it has
any trouble it goes back to GNOME's own by itself, and you can turn it off in the Everglass app.

## Signed, end to end

Elite and its seven modules are signed with Dino's key, on Dino's own PC. The
key is never on GitHub, and every signature is checked again before anything is published.
[How the signing works](docs/SIGNING.md).

## Remove

```sh
sh install.sh --remove
```

Then log out and back in. It turns Elite's extensions off and what they replaced back on, and removes
Elite itself and its seven module packages. Extensions you had before Elite stay,
but for those you switched to Everbar from. Your
settings are kept, so installing Elite again brings your desktop back as it was.

No `install.sh` any more? [Removing Elite](docs/INSTALL.md#removing-elite) has the commands to type.

What you can count on from one version to the next is in [Stability](docs/STABILITY.md).

## Help and news

- [Troubleshooting](docs/TROUBLESHOOTING.md): the usual problems, and the way out of each.
- [Report a problem or suggest something](https://github.com/djshiye/Elite/issues/new/choose).
- [What changed in each version](CHANGELOG.md).
- Found a security problem? Please [report it in private](SECURITY.md).

Elite is in English only for now.

## Credits

Elite sets up these extensions as they are released, each under its own license.

- [Everglass](https://github.com/djshiye/fedora-glass) (MIT, with some parts under other licenses), [Everbar](https://github.com/djshiye/Everbar) (GPL-2.0-or-later), [Spawn](https://github.com/djshiye/spawn) (GPL-2.0-or-later), [Tray Icons](https://github.com/djshiye/trayicons) (GPL-2.0-or-later), [Clipperino](https://github.com/djshiye/clipperino) (MIT), [Wheelguard](https://github.com/djshiye/wheelguard) (MIT) and [SoundMix](https://github.com/djshiye/SoundMix) (Apache-2.0) by Dino

Thank you to the authors of Dash to Panel, Just Perfection, Extension List and Deja Window, which Elite set up for its
people until Everbar.

Full details are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Elite's own code is
under the [Apache License 2.0](LICENSE).
