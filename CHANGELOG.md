# Changelog

What changed in each version of Elite, in words for the people who use it. Dates are the day a version was
published. Everglass, Everbar, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard have versions and release
notes of their own: **What's new** on the app's Updates page shows them.

Versions are `MAJOR.MINOR.PATCH`, newest first. The notes of each release on GitHub are taken from this file.

## [Unreleased]

## [1.0.1] - 2026-12-27

### Changed

- When you switch to Everbar, the extensions it replaces (Dash to Panel, Just Perfection, Deja Window and Extension List) are
  now **removed for good**. Elite no longer keeps a copy of each. They go at the first login on which Everbar runs, so you
  are never without a taskbar. If you switched with Elite 1.0.0, the copies it kept go too.
- If you say no, nothing changes: you keep yours.
- If one of them came as a system package, Elite turns it off and shows you the command that removes it.
- If you miss one, install it again from extensions.gnome.org. Your settings for it are still there.

### Fixed

- On Ubuntu, `install.sh` over a very old Elite (0.1) works again. Since 1.0.0 it stopped half way at Wheelguard.

## [1.0.0] - 2026-12-27

Elite 1.0. One install for a finished GNOME desktop on Fedora, Ubuntu and Arch, and from here on
[a promise](https://github.com/djshiye/Elite/blob/main/docs/STABILITY.md): no 1.x update breaks what you rely on.

### Added

- **Meet Everbar**, our own panel, written from scratch for GNOME: one bar for your apps, windows and system menus, with live
  window previews. It does the work of Dash to Panel, Just Perfection, Deja Window and Extension List, and more: window
  snapping, a system monitor, keep awake and desktop icons.
- If you use any of those four, Elite asks once whether you want to switch. **Say yes**, and your settings move over, what you
  had turned off stays off, and the old extensions are removed. Elite keeps a copy of each, so one can come back. **Say
  no**, and nothing changes. You can switch later with the button at the top of Elite.

### Changed

- Every module now comes as a signed package. The first login needs no internet and asks no questions, and updates of all
  seven come with your normal system updates.
- Elite no longer has pages for Dash to Panel, Just Perfection, Deja Window and Extension List. If you keep them, they go on
  working, and you change their settings in GNOME's Extensions app.
- Saved setups, restore points and computers that share one setup carry over to Everbar.
- If your computer missed Elite 0.9.4, run `install.sh` once more to get this version.

### Fixed

- The End key could stop a little past the end of a long list of settings on a busy computer. It now stops at the end.

## [0.9.4] - 2026-12-26

### Changed

- Elite is ready for **Everbar**, one extension of Dino's own that will do the work of Dash to Panel, Just Perfection,
  Deja Window and Extension List. This version only tells your system where Everbar's signed packages are, so that the
  next Elite can bring it. Nothing changes on your desktop yet.

### Fixed

- On Fedora, GNOME's Software could go on offering a version you had just gone back from, when you undid an update within
  seconds of installing it. Now it leaves that version out every time.

## [0.9.3] - 2026-12-26

### Changed

- Elite is ready for Everglass's new address. Everglass's updates will come from `djshiye.github.io/everglass` instead of
  `djshiye.github.io/fedora-glass`. Installing, updating, going back a version and removing work with whichever of the
  two answers, and every package must still be signed with the same key.
- A computer that missed the change gets Everglass's updates back when you run `install.sh` once more.

## [0.9.2] - 2026-12-25

### Changed

- **Fedora Glass is now called Everglass**, and Elite calls it that everywhere. It is the same module: your look, your
  settings, saved setups and restore points stay. Searching for the old name still finds it.
- New pictures and a new demo video, on a more colourful background.

### Fixed

- On Ubuntu, Elite no longer says it "was installed from a package file" when it is simply up to date.
- Everglass's move to its new package takes two updates on Fedora and Ubuntu. Updating in Elite does both at once.
- On Ubuntu, building Elite yourself with `--from-source` a second time no longer stops at "Packages were downgraded".

## [0.9.1] - 2026-12-25

### Changed

- Elite is ready for Fedora Glass's next version, 2.0.0, whose package has a new name: **everglass**. It comes with
  your normal system updates, and your look and settings stay. Updates, going back a version, Check and repair,
  installing and removing Elite know the package under both names.

## [0.9.0] - 2026-12-23

### Fixed

- Updating a very old Elite (0.1.0 to 0.1.5) works on every system: run `install.sh` again.
- On Ubuntu, `install.sh` works when you already have one of the modules, and when you run it twice.
- Building Elite yourself with `--from-source` works on Ubuntu, and on Arch such an Elite gets updates.
- On Arch, one of Elite's addresses being down no longer stops `pacman -Syu` for the whole system.
- Every page scrolls with the arrow keys, Page Up, Page Down, Home and End.
- A screen reader reads what each panel is about, once.
- The Overview shows one card for each cause, not one for each module.
- Searching for a module's name lists that module and its settings, not everything around it.
- A slow system no longer holds up the window. A page says "Checking…" while Elite is still asking.
- Cancelling the password for an update is no longer shown as a failure.
- The documents say what Elite really does today: where the signing key is, what the first install and login do,
  and which extensions Elite ships itself (none).

### Added

- **Removing Elite cleans up after itself.** `sh install.sh --remove` turns its extensions off, turns what they
  replaced back on, and removes the ones Elite installed for you. Any you had before stay. If the removal fails, Elite
  is turned on again. By hand: `elite setup --leave` first.
- **Installing Elite again brings your desktop back**, with your settings, and what you had off still off.
- [What stays the same through Elite 1.x](docs/STABILITY.md), in writing.
- On Arch, Elite says to wait when a system update brings a GNOME that it doesn't support yet.
- A page that says what to count on when GNOME changes, with the dates for GNOME 52.
- All ten modules are started together in a real GNOME on Fedora, Ubuntu and Arch every day.
- A troubleshooting page, a security policy, forms for reporting a problem, and this changelog.
- A plan for the day Elite's signing key is stolen or lost. Running `install.sh` once more moves a PC to the new
  key, and says so if that PC took a package from whoever else held the old one.
  [How it goes](docs/SIGNING.md#stolen-or-lost-key).

### Changed

- Elite asks for a minimum version of each module, so an old module is never left beside a newer Elite. Going back
  with **Go back** stops at that version.

## [0.5.0] - 2026-12-22

### Added

- **Undo a module's update.** If an update turns out bad, **Go back** on the Updates page or on the module's own
  page (or `elite undo`) brings back the version you had. Your settings stay, and the bad version is skipped until
  a newer one is out.
- When a module stops working after an update, Elite says so once as you log in, and offers the version you had.

## [0.4.0] - 2026-12-22

### Added

- **Keep your computers the same.** Pick a folder you already sync, on each computer. A setting you change on one
  changes on the others, also while Elite is closed. There is no account and no server of Elite's.
- The first time, you choose whose setup they share. What comes in later is said in one line, with Undo.
- New menu commands from another computer wait for your yes.
- A restore point is kept before changes from another computer come in, once a day at most.

## [0.3.2] - 2026-12-22

### Added

- Live previews for Deja Window and Extension List, and buttons that take you to a group of settings.

### Changed

- In a wide window, a module's name and a larger preview stay in view beside its settings, and a page keeps your
  place when the window changes size.
- **Load a setup** lists every command in full, and Undo afterwards brings everything back exactly.

### Fixed

- Fedora Glass: what you do last counts, however quickly, and changing its settings while it is off no longer
  turns it on.

## [0.3.1] - 2026-12-21

### Changed

- The Overview's picture of your desktop is much larger and fills the window.
- The first install of Elite turns on Fedora Glass's glass login screen. Elite tells you if its safety check
  turns it off again.

### Fixed

- Check and repair finds extensions whose files are empty or broken, and installs them again.

## [0.3.0] - 2026-12-21

### Added

- **Check and repair**, or `elite repair`: finds what is missing, clashing or stopped, and fixes it.
- **Restore points**: Elite keeps your settings before each update, so you can go back to them.
- **What's new**: each module's release notes, inside the app.

## [0.2.2] - 2026-12-21

### Fixed

- Upgrading to 0.2.0 or 0.2.1 could leave you without Dash to Panel, Just Perfection, Extension List and Deja
  Window, because GNOME skipped Elite's login step. That step runs again, and puts back your own copies of the
  four with your settings.

## [0.2.1] - 2026-12-21

### Added

- Picture choices, a picker for a spot on the screen, and quick picks for module settings.
- Live previews for Just Perfection, Spawn, Clipperino and SoundMix.
- An **Install** button for Dash to Panel, Just Perfection, Extension List and Deja Window.

### Fixed

- Those four get Elite's settings, and the app shows the versions you really have.

## [0.2.0] - 2026-12-21

### Changed

- **Each module now updates on its own.** Fedora Glass, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard are
  packages of their own, from their own signed repositories. Dash to Panel, Just Perfection, Extension List and
  Deja Window come from extensions.gnome.org. Elite itself carries none of them any more.

### Known problem

- Upgrading from 0.1 could lose the four from extensions.gnome.org. Fixed in 0.2.2.

## [0.1.6] - 2026-12-20

### Added

- The repositories of Elite's modules, which the move to 0.2.0 needs.

### Removed

- Support for GNOME 50 (Fedora 44 and Ubuntu 26.04). PCs that have Elite there keep 0.1.5.

## [0.1.5] - 2026-12-19

### Fixed

- **Check for updates** looks at the repository first, so it finds an update minutes after it is published.

## [0.1.4] - 2026-12-19

### Changed

- Clipperino 2.0.3: the history menu no longer lags when it opens.

## [0.1.3] - 2026-12-16

### Changed

- SoundMix 0.1.1: <kbd>Super</kbd>+<kbd>Shift</kbd>+<kbd>A</kbd> opens it, and its popup and mixer have fixes.

## [0.1.2] - 2026-12-16

### Added

- **SoundMix**, a volume slider for every app, as the tenth module.
- **Save your setup** and **Load a setup**, to take your settings to your other computers.

### Fixed

- Elite never saves settings that Wheelguard would reject, and never writes over a damaged Fedora Glass file.
- Upgrades to Ubuntu 26.10 keep Elite's updates coming.
- The app closes cleanly on a busy computer.

## [0.1.1] - 2026-12-11

### Added

- A signed package and repository for Ubuntu 26.10.

### Changed

- Wheelguard 1.15.0, with a new background service.
- Long lists in the app scroll faster and use less memory.

## [0.1.0] - 2026-12-11

### Added

- The first release: nine GNOME extensions, the Elite app to run them, and Dino's settings as the defaults, for
  Fedora, Ubuntu and Arch.

[Unreleased]: https://github.com/djshiye/Elite/compare/v1.0.1...main
[1.0.1]: https://github.com/djshiye/Elite/releases/tag/v1.0.1
[1.0.0]: https://github.com/djshiye/Elite/releases/tag/v1.0.0
[0.9.4]: https://github.com/djshiye/Elite/releases/tag/v0.9.4
[0.9.3]: https://github.com/djshiye/Elite/releases/tag/v0.9.3
[0.9.2]: https://github.com/djshiye/Elite/releases/tag/v0.9.2
[0.9.1]: https://github.com/djshiye/Elite/releases/tag/v0.9.1
[0.9.0]: https://github.com/djshiye/Elite/releases/tag/v0.9.0
[0.5.0]: https://github.com/djshiye/Elite/releases/tag/v0.5.0
[0.4.0]: https://github.com/djshiye/Elite/releases/tag/v0.4.0
[0.3.2]: https://github.com/djshiye/Elite/releases/tag/v0.3.2
[0.3.1]: https://github.com/djshiye/Elite/releases/tag/v0.3.1
[0.3.0]: https://github.com/djshiye/Elite/releases/tag/v0.3.0
[0.2.2]: https://github.com/djshiye/Elite/releases/tag/v0.2.2
[0.2.1]: https://github.com/djshiye/Elite/releases/tag/v0.2.1
[0.2.0]: https://github.com/djshiye/Elite/releases/tag/v0.2.0
[0.1.6]: https://github.com/djshiye/Elite/releases/tag/v0.1.6
[0.1.5]: https://github.com/djshiye/Elite/releases/tag/v0.1.5
[0.1.4]: https://github.com/djshiye/Elite/releases/tag/v0.1.4
[0.1.3]: https://github.com/djshiye/Elite/releases/tag/v0.1.3
[0.1.2]: https://github.com/djshiye/Elite/releases/tag/v0.1.2
[0.1.1]: https://github.com/djshiye/Elite/releases/tag/v0.1.1
[0.1.0]: https://github.com/djshiye/Elite/releases/tag/v0.1.0
