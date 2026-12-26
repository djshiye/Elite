# A module's bad update, undone

Two tests, for the two ways a module's update arrives. Run them as root, inside a throwaway system with
Elite's package installed. The Packages workflow runs both on Fedora, Ubuntu and Arch.

## Packages: `run.sh`

Tray Icons 1.4.1 replaced 1.4, which replaced 1.3. With the real signed packages from Tray Icons' own
repository, the system's own package manager (dnf, apt or pacman) and its password check (a rule for one test
account stands for typing the password), `check.py` goes through this:

- Nobody gets anywhere without the password, and the step that runs as root refuses a version, a package or a word
  that isn't a module's.
- An update, then `elite undo`: the version before is back, and nothing else on the system has changed.
- System updates, GNOME's Software (through PackageKit) and Elite leave the skipped version out. They did offer it
  before. On Fedora the same release built for the next Fedora is left out too, and so is an update that is undone
  within seconds, while PackageKit ignores what dnf tells it.
- `elite undo --newest`: the newest version again, nothing is skipped any more, and your own version locks or pins
  are as they were, to the letter.
- Back again, then a newer release: it comes with the next system update.
- That one is bad as well, and dnf or apt ends with an error although everything is done: it counts as done.
- Removing Elite leaves nothing behind: no pin, no lock, no hook.

## The four from extensions.gnome.org: `gnome.sh EXTENSIONS`

GNOME puts their updates in place as you log in and keeps nothing of the version before. One person logs in
four times, in GNOME's own order (`../upgrade-login/login.sh`):

1. All is well. GNOME downloads an update of Dash to Panel, and it is a bad one.
2. GNOME put it in place, and the taskbar is gone. Elite says so, once, and the person goes back.
3. The version before runs again, with their own settings. Then a good update comes.
4. GNOME brings that one by itself.

`EXTENSIONS` is a folder with the four extensions as extensions.gnome.org hands them out.
