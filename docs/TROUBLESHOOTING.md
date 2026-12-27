# Troubleshooting

Start with **Check and repair…** in the Elite app's menu, or run `elite repair` in a terminal. It finds what is
missing, clashing or stopped, and fixes what it can. The rest of this page is for what is left.

- [An extension is missing after the first login](#an-extension-is-missing-after-the-first-login)
- [An extension stopped working](#an-extension-stopped-working)
- [A setting changed, and I want the old one back](#a-setting-changed-and-i-want-the-old-one-back)
- [System updates stop, or show an error about djshiye.github.io](#system-updates-stop-or-show-an-error-about-djshiyegithubio)
- [An update isn't offered](#an-update-isnt-offered)
- [The login screen looks wrong](#the-login-screen-looks-wrong)
- [The desktop doesn't start properly](#the-desktop-doesnt-start-properly)
- [Go back to an earlier Elite](#go-back-to-an-earlier-elite)
- [Report a problem](#report-a-problem)

## An extension is missing after the first login

GNOME only finds newly installed extensions as you log in, and Elite turns them on right then. So log out and back in
once, then run `elite repair`.

**Dash to Panel, Just Perfection, Deja Window or Extension List is gone?** Once you switch to Everbar, it does their work, with the settings
you had. Its page in the app has a switch for each part. The old extensions are removed for good
at the first login on which Everbar runs. If you miss one, install it again from
[extensions.gnome.org](https://extensions.gnome.org): your settings for it are still there, and Everbar leaves that work to it.

**One of them is still in GNOME's list, but off?** Then it also came as a system package, for everyone on this computer, and
Elite only turned it off. Your package manager removes it. For Dash to Panel, for example:

| System | Command |
| --- | --- |
| Fedora | `sudo dnf remove gnome-shell-extension-dash-to-panel` |
| Ubuntu | `sudo apt remove gnome-shell-extension-dash-to-panel` |
| Arch | `sudo pacman -R gnome-shell-extension-dash-to-panel` |

## An extension stopped working

1. Log out and back in. GNOME can't restart a failed extension while you are logged in.
2. Still broken, and it was updated lately? Open **Updates** in the app and press **Go back to…** beside it. More than two
   weeks later, that is in the **⋯** menu on the module's page. In a terminal it is `elite undo spawn`, for example. You get the version you had, and the bad one is skipped until
   a newer one is out. `elite undo` alone lists what can go back.
3. Otherwise turn it off on its page, or with `elite disable <module>`, and [report it](#report-a-problem).

`elite list` shows the names to use for `<module>`.

## A setting changed, and I want the old one back

- **One setting:** the small undo arrow beside it goes back to Elite's default.
- **A whole module:** **Back to Elite defaults** on its page.
- **Everything, as it was before an update:** **Restore points…** in the app's menu.

## System updates stop, or show an error about djshiye.github.io

Elite and its seven modules each update from their own address at `djshiye.github.io`. If one of them can't be
reached, wait a few minutes and try again: a new version may be going up right then. If you can't wait:

**Fedora** skips the one that fails and updates everything else. Nothing to do.

**Ubuntu** shows an error for the one that fails, but the rest still updates:

```sh
sudo apt update; sudo apt upgrade
```

**Arch** shows an error for the one that fails, uses the last list your computer kept, and updates everything else.
Nothing to do.

Elite 0.5.0 and older can't do that yet: there `pacman` stops with `failed to synchronize all databases`. Turn the one
that fails off for now. This example is for `spawn`: put the name from
pacman's message in its place.

```sh
sudo sed -i '/^\[spawn\]$/,/^Server/s/^/#/' /etc/pacman.conf
sudo pacman -Syu
```

Turn it on again later, or that module gets no more updates:

```sh
grep -qx '\[spawn\]' /etc/pacman.conf || sudo sed -i '/^#\[spawn\]$/,/^#Server/s/^#//' /etc/pacman.conf
```

If the message is about **`djshiye.github.io/fedora-glass`**: that is Everglass's old address, which goes away for good
when its new one, `djshiye.github.io/everglass`, starts. Everglass 2.0.1 and newer know both. On Arch, a line about the
old one is then no problem: `pacman` goes on to the new one. A computer that missed the change gets no more Everglass
updates until you [run the installer](INSTALL.md#the-quick-way) once more. Your settings stay.

If the message is about a **signature** or a **key** instead, don't turn the check off. Try again in an hour, and if
it stays, [report it](#report-a-problem).

## An update isn't offered

- Press **Check again** on the app's Updates page. It asks for a fresh list, where your system may use one that is
  up to an hour old.
- A version you went back from is skipped on purpose. The Updates page lists it under **Skipped updates**.
- **Elite itself stays at 0.9.3 or older**, or `pacman` says `cannot resolve "everbar"`: this computer missed Elite
  0.9.4, which tells it where Everbar is. [Run the installer](INSTALL.md#the-quick-way) once more. Your settings stay.
- On Ubuntu, use `sudo apt upgrade`. The older `apt-get upgrade` holds Elite back when it needs a new package.
- On Arch, an Elite that you installed from a downloaded file gets no updates until you run `install.sh` once.

## The login screen looks wrong

The first install turns on Everglass's glass login screen. It is on trial until you log in through it once, and
turns itself off at the next start if it had trouble. To turn it off yourself:

- in the **Everglass** app, under **Lock and login**;
- or, if you can't log in, press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>F3</kbd> at the login screen, log in there, and
  run `sudo fedora-glass login-screen off`.

## The desktop doesn't start properly

1. At the login screen press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>F3</kbd> and log in with your name and password.
2. Turn all extensions off:

   ```sh
   gsettings set org.gnome.shell disable-user-extensions true
   ```

3. Restart the computer with `systemctl reboot` and log in as usual.
4. In the Elite app, turn off the module you suspect. Then open **Check and repair…**, which turns extensions back
   on in GNOME, and log out and back in.

## Go back to an earlier Elite

The two versions before the newest stay available. Your settings are kept. The next system update brings the newest
version again, so please [report](#report-a-problem) why you went back.

- **Fedora:** `sudo dnf downgrade elite`
- **Ubuntu:** `apt list -a elite` shows the versions. Then, for example: `sudo apt install elite=0.4.0-1+gnome51`
- **Arch:** for example `sudo pacman -U https://djshiye.github.io/Elite/arch/elite-0.4.0-1-x86_64.pkg.tar.xz`

## Report a problem

[Open a report](https://github.com/djshiye/Elite/issues/new/choose) and paste Elite's own summary in it: **Check and
repair…**, then **Copy report**, or `elite repair --report`. It holds versions, which modules are on, and errors. It
leaves out your settings and the name of your home folder. Please read it before you send it.

A security problem goes [in private](../SECURITY.md) instead.
