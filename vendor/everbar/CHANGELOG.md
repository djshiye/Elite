# Changelog

What changed in each version of Everbar, in words for the people who use it. Versions are `MAJOR.MINOR.PATCH`,
newest first.

## [1.0.1] - 2026-12-26

- Coming from Dash to Panel, see-through window previews stay see-through. The amount came over, but the switch that
  turns it on did not. With Everglass they were right already.

## [1.0.0] - 2026-12-26

The first release: one bar for your apps, windows and system menus on GNOME 51, written from scratch. It comes in
eight parts, and each one has its own switch.

**On from the start**

- **The bar:** any edge of the screen, on one screen or all of them, with its own size, length and order on each. Live
  window previews, badges and progress on the icons, number keys, and hiding when you don't need it.
- **Desktop tweaks:** show, hide or move parts of GNOME.
- **Window memory:** windows open at the size and place you left them.
- **Extension menu:** turn your GNOME extensions on and off from the bar.
- **Window snapping:** drag a window into a corner, or hold Ctrl while you drag to drop it into a zone.

**Off until you turn them on**

- **Keep awake:** a switch in Quick Settings that keeps the screen on.
- **System monitor:** processor, memory, temperature and network on the bar.
- **Desktop icons:** the files in your Desktop folder, on the desktop.

**Moving in**

- Everbar takes over from Dash to Panel, Just Perfection, Deja Window and Extension List. The first time it runs, it
  brings their settings over. It only reads them, so they stay as they were.
- `everbar-enable` turns Everbar on and those extensions off. `everbar-enable --remove` puts everything back.
- It works together with Everglass 2.0.1 and Spawn 1.10.1, or newer.

**Not tried yet:** a real touchscreen.

[1.0.1]: https://github.com/djshiye/Everbar/releases/tag/v1.0.1
[1.0.0]: https://github.com/djshiye/Everbar/releases/tag/v1.0.0
