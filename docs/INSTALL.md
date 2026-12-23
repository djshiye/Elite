# Installing Elite

Elite is a harness: installing it brings Fedora Glass, Tray Icons, SoundMix, Clipperino, Spawn
and Wheelguard, each as its own package from its own signed repository (so each updates on its
own), plus the Elite app to manage them. Dash to Panel, Just Perfection, Extension List and Deja
Window are installed for you at your first login, from extensions.gnome.org.
It works on **Fedora 45**, **Ubuntu 26.10** and **Arch** with **GNOME 51 or newer**. GNOME 50
(Fedora 44, Ubuntu 26.04) is no longer supported since 19 December 2026: PCs that have Elite there
keep Elite 0.1.5.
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

It adds Elite's signed repository, and the six module repositories, to your package manager
(`dnf`, `apt` or `pacman`) and installs Elite from them, which installs the six module packages
with it. Each module package keeps its own repository, so nothing else is left behind on Fedora and
Ubuntu (on Arch the `[elite]` and module blocks stay in `/etc/pacman.conf`). It asks for your
password. Then **log out and back in**: Elite turns its
extensions on for you, with Dino's settings. From then on, your normal system update brings new
versions.

Every package and repository index, Elite's and the modules', is signed with Dino's own key
([how the signing works](SIGNING.md)). The script trusts the key only if its fingerprint is
exactly `D49A 3081 6825 7FDB F9D5 AE14 BD1A C1C6 F56A 7252`, so a swapped key file is refused.

On Arch, `pacman -Syu elite` also upgrades the rest of your system: Arch does not support
installing one package from a freshly synced repository without it.

## By hand

The same steps as the script, if you prefer to type them. Elite depends on the six module
packages, so your package manager has to know their repositories for the install. Each snippet
below adds them for this one command.

**Fedora**

```sh
k=$(mktemp) && curl -fsSLo "$k" https://djshiye.github.io/Elite/RPM-GPG-KEY-elite &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Elite key."; false; }; } &&
sudo install -Dm644 "$k" /etc/pki/rpm-gpg/RPM-GPG-KEY-elite && sudo rpm --import "$k" &&
printf '[elite-setup]\nname=Elite\nbaseurl=https://djshiye.github.io/Elite/rpms/\nincludepkgs=elite elite-*\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite\nmetadata_expire=1h\n' | sudo tee /etc/yum.repos.d/elite-setup.repo >/dev/null &&
sudo dnf install --refresh $(for m in fedora-glass:rpms trayicons:rpms SoundMix:rpms clipperino:rpm spawn:rpms wheelguard:rpms; do
  s=${m%%:*}; d=${m##*:}; id=$(echo "$s" | tr A-Z a-z)
  printf -- '--repofrompath=elite-setup-%s,https://djshiye.github.io/%s/%s/ --setopt=elite-setup-%s.gpgcheck=1 --setopt=elite-setup-%s.repo_gpgcheck=1 --setopt=elite-setup-%s.gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite --setopt=elite-setup-%s.includepkgs=%s ' "$id" "$s" "$d" "$id" "$id" "$id" "$id" "$id"
done) elite
sudo rm -f /etc/yum.repos.d/elite-setup.repo
```

**Ubuntu**

Ubuntu 26.10 (GNOME 51) uses the repository at `/apt/gnome51/`.

```sh
k=$(mktemp) && wget -qO "$k" https://djshiye.github.io/Elite/RPM-GPG-KEY-elite &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Elite key."; false; }; } &&
sudo install -Dm644 "$k" /usr/share/keyrings/elite.asc &&
{ for u in Elite/apt/gnome51 fedora-glass/apt trayicons/apt SoundMix/apt clipperino/apt spawn/apt wheelguard/apt; do
  printf 'Types: deb\nURIs: https://djshiye.github.io/%s/\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n\n' "$u"
done; } | sudo tee /etc/apt/sources.list.d/elite-setup.sources >/dev/null &&
sudo apt update && sudo apt install elite
sudo rm -f /etc/apt/sources.list.d/elite-setup.sources
```

**Arch Linux**

```sh
k=$(mktemp) && curl -fsSLo "$k" https://djshiye.github.io/Elite/RPM-GPG-KEY-elite &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Elite key."; false; }; } &&
sudo pacman-key --add "$k" &&
sudo pacman-key --lsign-key D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 &&
for r in elite:Elite fedora-glass:fedora-glass trayicons:trayicons soundmix:SoundMix clipperino:clipperino spawn:spawn wheelguard:wheelguard; do
  grep -q "^\[${r%%:*}\]" /etc/pacman.conf || printf '\n[%s]\nSigLevel = Required DatabaseRequired\nServer = https://djshiye.github.io/%s/arch\n' "${r%%:*}" "${r##*:}" | sudo tee -a /etc/pacman.conf >/dev/null
done &&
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

The package it builds still adds Elite's signed repository, so later updates come from there. The
six module packages come from their own signed repositories, which the script adds for the install.

## Coming from the separate extensions, or from Elite 0.1

If you already have Fedora Glass, Tray Icons, SoundMix, Clipperino, Spawn or Wheelguard installed
on their own, nothing changes: they are the very packages Elite installs, and their own repositories
keep updating them. Installing Elite just makes them required, so removing one removes Elite too.

Upgrading from Elite 0.1: Elite 0.1 carried all ten extensions itself. Elite 0.2 does not: the same
update installs each of Dino's six as a package of its own (their files move over in that one
upgrade), and the other four, Dash to Panel, Just Perfection, Extension List and Deja Window, are
installed for you at your next login from extensions.gnome.org. Your settings stay. On Fedora and
Ubuntu the temporary repositories Elite 0.1.6 added for the module packages are removed
(each module package keeps its own); on Arch Elite 0.1.6's blocks in `/etc/pacman.conf` stay, because
they are how pacman finds the module packages. If you are on Elite 0.1.5 or older, update to 0.1.6
first: it is the version that adds those repositories.

## What happens at your first login

The login screen may already look different: the first install of Elite turns on Fedora Glass's **glass
login screen**. It is on trial until you log in through it once, and goes back to GNOME's own by itself if
it has trouble. To turn it off, open the Fedora Glass app, **Lock and login**.

**Be online for this login.** Elite downloads four extensions from extensions.gnome.org, and GNOME asks you
to confirm each one: press **Install** four times. If you are offline, Elite tries again at your next login. If
you press Cancel, it doesn't ask again: the extension's page in the Elite app has an **Install** button.

Once per person, Elite:

1. installs Dash to Panel, Just Perfection, Extension List and Deja Window from extensions.gnome.org, unless
   you have them already (the other six came as packages), and turns on its extensions, keeping every other
   extension you had on;
2. on Ubuntu, turns off Ubuntu Dock and Ubuntu AppIndicators, which would clash with Dash to
   Panel and Tray Icons (the Elite app can turn them back on);
3. copies the Fedora Glass and Wheelguard settings into `~/.config`, only if you have none;
4. on Arch, if you had the separate Fedora Glass package, asks once whether to turn the glass
   login screen back on (pacman turns it off during the switch). One click and your password
   bring it back.

Every extension starts with Elite's settings. Anything you already changed stays as you set it, and
**Back to Elite defaults** in the app goes back to Elite's values.

## Updating and removing

Elite and each of its six module packages update with the rest of your system (`sudo dnf upgrade`,
`sudo apt update && sudo apt upgrade`, `sudo pacman -Syu`), each from its own repository. The Elite
app can check for updates too.

If a module's update turns out bad, go back to the version you had: on the app's Updates page, under
**Recently updated**, or with `elite undo <module>`. Your settings stay, and that update is skipped until
a newer one is out. For the six packages your system asks for your password.

To remove it all: `sh install.sh --remove`, which removes Elite and the module packages it brought.
By hand, name them too, e.g. `sudo dnf remove elite fedora-glass trayicons soundmix clipperino spawn
wheelguard` (`apt remove`, `pacman -R` likewise); without them, `elite` alone leaves the six installed.
Your own settings are kept.
