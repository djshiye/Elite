# Installing Elite

Elite installs Fedora Glass, Dash to Panel, Just Perfection, Spawn, Clipperino, Wheelguard,
Extension List, Deja Window and Tray Icons in one package, with the Elite app to manage them.
It works on **Fedora 45**, **Ubuntu 26.04 and 26.10** and **Arch** with **GNOME 50 or newer**.
Fedora 45 is the Fedora Elite is made for; on Fedora 44, build it with `--from-source` (below).
The ready-made packages are for 64-bit Intel and AMD PCs (x86_64); on other computers, build it
with `--from-source` too.

## The quick way

Open a terminal and run:

```sh
curl -fsSLO https://raw.githubusercontent.com/djshiye/Elite/main/install.sh
sh install.sh
```

(No `curl` on your Ubuntu? Use `wget -q https://raw.githubusercontent.com/djshiye/Elite/main/install.sh`
for the first line.)

It adds Elite's signed repository to your package manager (`dnf`, `apt` or `pacman`) and
installs Elite from it. It asks for your password. Then **log out and back in**: Elite turns its
extensions on for you, with Dino's settings. From then on, your normal system update brings new
versions.

Every package and repository index is signed with Dino's own key
([how the signing works](SIGNING.md)). The script trusts the key only if its fingerprint is
exactly `D49A 3081 6825 7FDB F9D5 AE14 BD1A C1C6 F56A 7252`, so a swapped key file is refused.

On Arch, `pacman -Syu elite` also upgrades the rest of your system: Arch does not support
installing one package from a freshly synced repository without it.

## By hand

The same steps as the script, if you prefer to type them.

**Fedora**

```sh
k=$(mktemp) && curl -fsSLo "$k" https://djshiye.github.io/Elite/RPM-GPG-KEY-elite &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Elite key."; false; }; } &&
sudo install -Dm644 "$k" /etc/pki/rpm-gpg/RPM-GPG-KEY-elite && sudo rpm --import "$k" &&
printf '[elite-setup]\nname=Elite\nbaseurl=https://djshiye.github.io/Elite/rpms/\nincludepkgs=elite elite-*\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite\nmetadata_expire=1h\n' | sudo tee /etc/yum.repos.d/elite-setup.repo >/dev/null &&
sudo dnf install elite
sudo rm -f /etc/yum.repos.d/elite-setup.repo
```

**Ubuntu**

Ubuntu 26.04 (GNOME 50) uses the repository at `/apt/`, as below. On Ubuntu 26.10 (GNOME 51),
change `/apt/` to `/apt/gnome51/` in the fourth line.

```sh
k=$(mktemp) && wget -qO "$k" https://djshiye.github.io/Elite/RPM-GPG-KEY-elite &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Elite key."; false; }; } &&
sudo install -Dm644 "$k" /usr/share/keyrings/elite.asc &&
printf 'Types: deb\nURIs: https://djshiye.github.io/Elite/apt/\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n' | sudo tee /etc/apt/sources.list.d/elite-setup.sources >/dev/null &&
sudo apt update && sudo apt install elite
sudo rm -f /etc/apt/sources.list.d/elite-setup.sources
```

**Arch Linux**

```sh
k=$(mktemp) && curl -fsSLo "$k" https://djshiye.github.io/Elite/RPM-GPG-KEY-elite &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Elite key."; false; }; } &&
sudo pacman-key --add "$k" &&
sudo pacman-key --lsign-key D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 &&
{ grep -q '^\[elite\]' /etc/pacman.conf || printf '\n[elite]\nSigLevel = Required DatabaseRequired\nServer = https://djshiye.github.io/Elite/arch\n' | sudo tee -a /etc/pacman.conf >/dev/null; } &&
sudo pacman -Syu elite
```

If dnf asks you to accept the key, check that it shows `D49A308168257FDBF9D5AE14BD1AC1C6F56A7252`
and answer `y`.

## Build it yourself

If your system has no ready-made package (for example a Fedora or Ubuntu release newer than the
latest Elite build), build it on your own computer instead:

```sh
git clone https://github.com/djshiye/Elite
sh Elite/install.sh --from-source
```

The package it builds still adds Elite's signed repository, so later updates come from there.

## Coming from the separate extensions

If you already have Fedora Glass, Tray Icons, Wheelguard or any of the other extensions installed
on their own, Elite takes them over: the separate copies are removed and your settings stay. Their
own repositories can stay too; they no longer give you anything Elite already has.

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

Elite updates with the rest of your system (`sudo dnf upgrade`, `sudo apt update && sudo apt upgrade`,
`sudo pacman -Syu`). The Elite app can check for updates too.

To remove it: `sh install.sh --remove`, or `sudo dnf remove elite`, `sudo apt remove elite`,
`sudo pacman -R elite`. Your own settings are kept.
