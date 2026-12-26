# A module's bad update, undone

Run `run.sh` as root, inside a throwaway system with Elite's package installed. The Packages workflow runs it on
Fedora, Ubuntu and Arch.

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
