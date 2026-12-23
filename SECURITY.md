# Security

## Report a problem privately

Please don't open a public issue for a security problem. Use
[**Report a vulnerability**](https://github.com/djshiye/Elite/security/advisories/new) instead (it is also under
this repository's **Security** tab). Only the maintainer sees it, so a fix can be out before the problem is public.

Say what you found, how to make it happen, and which Elite you have (`elite version`). Attach logs only there.

A problem in one module is best reported to that module. If you aren't sure which it is, report it here.

- [Fedora Glass](https://github.com/djshiye/fedora-glass), [Tray Icons](https://github.com/djshiye/trayicons),
  [SoundMix](https://github.com/djshiye/SoundMix), [Clipperino](https://github.com/djshiye/clipperino),
  [Spawn](https://github.com/djshiye/spawn) and [Wheelguard](https://github.com/djshiye/wheelguard) are made by the
  same maintainer, so a report here reaches the right person too.
- [Dash to Panel](https://github.com/home-sweet-gnome/dash-to-panel),
  [Just Perfection](https://gitlab.gnome.org/jrahmatzadeh/just-perfection),
  [Extension List](https://github.com/tuberry/extension-list) and
  [Deja Window](https://github.com/ihpled/deja-window) are other people's projects. Elite installs them from
  extensions.gnome.org and doesn't change them.

## Which versions get fixes

Only the newest release. Your normal system update brings it (`dnf upgrade`, `apt upgrade` or `pacman -Syu`).

## What matters most

Elite runs as you, not as root. These parts can do the most harm if they are wrong:

- **The step that runs as root**: `/usr/libexec/elite-module-version`, which puts back a module's earlier version
  after your password.
- **What runs as root when the package is installed, updated or removed**, including the script that asks Fedora
  Glass to turn on the glass login screen at the first install.
- **`install.sh`**, and which signing key it trusts.
- **How packages are built, signed and published**: [docs/SIGNING.md](docs/SIGNING.md).
- **Setup files and the synced folder**: what they can change, and the commands they can add to a menu.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), section 11, says how each of these is kept safe.
