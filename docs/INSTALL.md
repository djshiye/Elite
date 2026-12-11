# Installing Elite

Elite installs Fedora Glass, Dash to Panel, Just Perfection, Spawn, Clipperino, Wheelguard,
Extension List, Deja Window and Tray Icons in one package, with the Elite app to manage them.
It works on **Fedora**, **Ubuntu** and **Arch** with **GNOME 50 or newer**.

## The quick way

Open a terminal and run:

```sh
curl -fsSLO https://raw.githubusercontent.com/djshiye/Elite/main/install.sh
sh install.sh
```

It finds the right package for your system, checks it, and installs it with your own package
manager (`dnf`, `apt` or `pacman`). It asks for your password once. Then **log out and back
in**: Elite turns its extensions on for you, with Dino's settings.

If your system has no ready-made package yet (for example a Fedora or Ubuntu release newer than
the latest Elite build), build it on your own computer instead:

```sh
git clone https://github.com/djshiye/Elite
sh Elite/install.sh --from-source
```

## By hand

Download the file for your system from the newest
[release](https://github.com/djshiye/Elite/releases), check it against `SHA256SUMS`, then:

| System | Command |
| --- | --- |
| Fedora 45 | `sudo dnf install ./elite-fedora-45.noarch.rpm` |
| Fedora 44 | `sudo dnf install ./elite-fedora-44.noarch.rpm` |
| Ubuntu | `sudo apt install ./elite-ubuntu-26.04_all.deb` |
| Arch | `sudo pacman -U elite-arch-any.pkg.tar.zst` |

## What happens at your first login

Once per person, Elite:

1. turns on its extensions, and keeps every other extension you had on;
2. on Ubuntu, turns off Ubuntu Dock and Ubuntu AppIndicators, which would clash with Dash to
   Panel and Tray Icons (the Elite app can turn them back on);
3. copies the Fedora Glass and Wheelguard settings into `~/.config`, only if you have none;
4. on Arch, if you had the separate Fedora Glass package, asks once whether to turn the glass
   login screen back on (pacman turns it off during the switch). One click and your password
   bring it back.

Every extension's settings arrive as **defaults**. Anything you already changed stays as you
set it, and "Reset" in a settings page goes back to Elite's value.

## Updating and removing

Elite updates with the rest of your system. The Elite app can check for updates too.

To remove it: `sh install.sh --remove`, or `sudo dnf remove elite`, `sudo apt remove elite`,
`sudo pacman -R elite`. Your own settings are kept.
