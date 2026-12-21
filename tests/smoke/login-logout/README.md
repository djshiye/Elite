# The login screen, before a login and after a logout

`run.sh` turns the glass login screen on the way a first install of Elite does, then goes through what a
person does: the PC starts, the login screen shows, they log in, log out, and the login screen comes back.
It uses the real Fedora Glass package, GDM's own settings profile and GNOME Shell in GDM's mode. It then
restarts, and holds the power button down in the middle of a start, to see that Fedora Glass's safety check
turns the glass off, that nothing turns it on again by itself, and that Elite says so.

What it can't cover, because it runs in a container without a screen or a graphics chip:

- GDM itself: GNOME Shell is started here with what GDM would give it, and no password is typed.
- Graphics chips. The black screen after a logout on 2026-12-21 came from GNOME picking the processor's
  built-in graphics, which had no screen attached. Only a PC with two graphics chips shows that.
