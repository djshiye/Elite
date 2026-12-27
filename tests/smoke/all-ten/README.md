# All modules together

(The folder and the workflow keep the name `all-ten` from when there were ten: the modules' own releases call them by
it.) Installs Elite and its modules from their live, signed repositories, logs a new user in twice in a real, headless GNOME Shell (`elite setup` runs at the
first login), and looks at the second login: is every module on, and did any of them cause an error?

A module that only starts shows little, so the login is used a bit: an app opens with a window, a tray icon
and a copied text (`../gnome-next/app.py`), every menu in the panel opens once, and so does the overview.

    tests/smoke/all-ten/run.sh                    # what people have right now
    tests/smoke/all-ten/run.sh trayicons out/     # then with the new Tray Icons package from out/ over it

Run it as root in a disposable Fedora, Ubuntu or Arch container: it changes the system. It takes about two
minutes on a fast connection.

It runs every day, and before every release of one of the modules (`.github/workflows/all-ten.yml`,
called by each module's `release.yml`).

## When it stops a release

- The new package doesn't work, or its module gives an error.
- Another module worked before the new package and doesn't after it.
- The test couldn't tell: GNOME Shell gave no answer. Run it again.

A module that is broken with and without the new package is a warning. That release has no part in it, and
the daily run fails about it anyway.

## The next GNOME's code, before any distribution has it

    git clone --depth 1 https://gitlab.gnome.org/GNOME/gnome-shell
    GNOME_JS=$PWD/gnome-shell/js tests/smoke/all-ten/run.sh

This puts GNOME Shell's newest JavaScript over the installed one. It works as long as the parts of
GNOME Shell written in C haven't changed too much, so a login that gives no answer says nothing. What it
does find is real: on 2026-12-23 it found five modules that GNOME 52 would have broken
([docs/GNOME-VERSIONS.md](../../../docs/GNOME-VERSIONS.md)).
