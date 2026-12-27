# Elite for Fedora. Built from a `git archive` of the repository (prefix elite-<version>/).
# Elite is a harness: it ships the elite command, its library, the control app and the registry
# of Dino's seven modules, and depends on them, each its own package from its own
# repository. The build needs no network and compiles nothing.

# The one source of truth for the version is the VERSION file. It is read when the spec is
# parsed (run rpmbuild from the repository root, or pass --define "elite_version X").
%{!?elite_version:%global elite_version %{lua:
local f = io.open("VERSION") or io.open(rpm.expand("%{_sourcedir}") .. "/VERSION")
assert(f, "no VERSION file: run rpmbuild from the repository root or define elite_version")
local v = f:read("*l"):gsub("%s", "")
f:close()
assert(v:match("^[0-9][0-9.]*$"), "VERSION must be digits and dots")
print(v)}}

# The GNOME Shell this build is for (the registry is made for one major). Override with
# --define "shell_major 51".
%{!?shell_major:%global shell_major %(rpm -q --qf '%%{VERSION}' gnome-shell 2>/dev/null | cut -d. -f1)}

Name:           elite
Version:        %{elite_version}
Release:        1%{?dist}
Summary:        Dino's GNOME desktop: the app and command that set up his extensions

License:        Apache-2.0
URL:            https://github.com/djshiye/Elite
Source0:        %{name}-%{version}.tar.gz
# It holds no compiled code, but stays built for the machine's architecture like the module
# packages it depends on (Wheelguard's service and SoundMix's engine are programs).
%global debug_package %{nil}

# gnome-shell tells the build which GNOME it is for (shell_major above); glib2's
# glib-compile-schemas checks the defaults override against the modules' schemas
BuildRequires:  gnome-shell
BuildRequires:  python3
BuildRequires:  glib2
# owners of the shared folders the file list below must not claim
BuildRequires:  hicolor-icon-theme
BuildRequires:  systemd
BuildRequires:  polkit

# Dino's seven modules, each from its own signed repository (docs/ARCHITECTURE.md). The package
# name of each is its module id, and it installs exactly what Elite used to install for it, so
# `dnf upgrade` updates each one on its own. Installing Elite brings all seven.
# tests/test_packaging.py checks this list against modules/*/module.json.
Requires:       fedora-glass >= 1.7.20
Requires:       trayicons >= 1.4.1
Requires:       soundmix >= 0.1.2
Requires:       clipperino >= 2.1.0
Requires:       spawn >= 1.10.1
Requires:       wheelguard >= 1.15.1
Requires:       everbar >= 1.0.0

# No upper bound on GNOME: it would hold back a Fedora upgrade. A new GNOME major gets a
# rebuild, and `elite` warns about an extension built for an older one.
Requires:       gnome-shell >= %{shell_major}
# Undoing a module's update (/usr/libexec/elite-module-version) goes through pkexec
Requires:       polkit
Requires:       glib2
Requires:       dconf
Requires:       python3
Requires:       python3-gobject
# The Elite app (Qt Quick): Qt for Python, the QML modules it imports, Qt's Wayland client and
# xdg-shell plugins (a native Wayland window, never XWayland), the SVG plugins for its icons,
# and GNOME's interface font. Listed even where another package pulls them in today.
Requires:       python3-pyside6
Requires:       qt6-qtdeclarative
Requires:       qt6-qtwayland
Requires:       qt6-qtsvg
Requires:       adwaita-sans-fonts
Requires:       hicolor-icon-theme

%description
Elite is Dino's GNOME setup, one command and one app. Installing it brings Everglass,
Everbar, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard, each as its own package from
its own repository, so each updates on its own. Its app turns each extension on or off, changes
its settings and keeps it up to date.

Out of the box every extension starts with Dino's own settings. They are installed as
defaults, so your own changes stay yours and "Reset" goes back to them. At your first login
after installing, Elite turns the extensions on for you (once); log out and back in if they
do not show up straight away.

%prep
%autosetup -n %{name}-%{version}

%build
# Nothing to build.

%install
sh packaging/install-tree.sh %{buildroot} %{shell_major}
install -d %{buildroot}%{_docdir}/%{name} %{buildroot}%{_licensedir}/%{name}
install -pm644 README.md docs/INSTALL.md %{buildroot}%{_docdir}/%{name}/
install -pm644 LICENSE %{buildroot}%{_licensedir}/%{name}/
# The signed repository that `dnf upgrade` updates Elite from, and the public key its
# packages are signed with (docs/SIGNING.md). The key is a plain file, not configuration:
# a new key arrives with an update. (Each module package brings its own repository file and
# uses this same key.)
install -Dpm644 packaging/elite.repo %{buildroot}%{_sysconfdir}/yum.repos.d/elite.repo
install -Dpm644 packaging/RPM-GPG-KEY-elite %{buildroot}%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-elite
# The file list: every file the tree holds, plus the folders that are Elite's own. Docs and
# licence are listed by hand in %%files.
(cd %{buildroot}
 find . \( -type f -o -type l \) ! -path './etc/*' ! -path '.%{_docdir}/%{name}/*' ! -path '.%{_licensedir}/%{name}/*' \
     | sed -e 's|^\.||' -e 's|.*|"&"|'
 # Files in /etc are configuration: your edits survive an upgrade. The signing key is not.
 find ./etc \( -type f -o -type l \) ! -path './etc/pki/rpm-gpg/*' | sed -e 's|^\.||' -e 's|.*|%%config(noreplace) "&"|'
 find ./etc/pki/rpm-gpg -type f | sed -e 's|^\.||' -e 's|.*|"&"|'
 # Folders: Elite owns every folder it adds that no installed package owns already
 # (BuildRequires above pull in the usual owners: filesystem, glib2, hicolor, systemd), so
 # removing Elite leaves nothing behind.
 find . -mindepth 1 -type d | sed 's|^\.||' | while read -r d; do
     case "$d" in %{_docdir}/%{name}|%{_licensedir}/%{name}) continue ;; esac   # %%doc and %%license own these
     rpm -qf "$d" >/dev/null 2>&1 || printf '%%%%dir "%%s"\n' "$d"
 done
) > elite.files

%check
test -x %{buildroot}%{_bindir}/elite
test -f %{buildroot}%{_datadir}/elite/registry.json
test -f %{buildroot}%{_datadir}/glib-2.0/schemas/90_elite.gschema.override
test -f %{buildroot}%{_sysconfdir}/xdg/autostart/io.github.djshiye.Elite.Setup.desktop
# Elite ships no module: no extension, no module schema, no program of one
test ! -e %{buildroot}%{_datadir}/gnome-shell
test -z "$(find %{buildroot}%{_datadir}/glib-2.0/schemas -name '*.gschema.xml')"
test ! -e %{buildroot}%{_prefix}/lib/elite/hooks

%posttrans
# The first install only: an update never touches the login screen. (%%post, which knows which one it is,
# runs before the other packages of the transaction are all in; this runs after them.)
if [ -e /run/elite-first-install ]; then
    rm -f /run/elite-first-install
    %{_datadir}/elite/login-glass-first-install.sh || :
fi

%post
if [ $1 -eq 1 ]; then : > /run/elite-first-install || : ; fi
# When Elite came to this PC: after a removal, `elite setup` starts anew for each person (core/elite/setup.py).
if [ $1 -eq 1 ]; then mkdir -p %{_sharedstatedir}/elite && : > %{_sharedstatedir}/elite/installed || : ; fi

%preun
# Removed, not updated: versions of the modules that Elite was told to skip (elite undo) are skipped no longer.
# Without Elite nobody could say why a module gets no updates.
if [ $1 -eq 0 ]; then %{_libexecdir}/elite-module-version forget || : ; fi

%postun
if [ $1 -eq 0 ]; then
    rm -f %{_sharedstatedir}/elite/installed || :
    rmdir %{_sharedstatedir}/elite 2>/dev/null || :
fi

%files -f elite.files
%license %{_licensedir}/%{name}
%doc %{_docdir}/%{name}

%changelog
* Sun Dec 27 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 1.0.1-1
- When you switch to Everbar, the extensions it replaces (Dash to Panel, Just Perfection, Deja Window and Extension List) are now removed for good. Elite no longer keeps a copy of each. They go at the first login on which Everbar runs, so you are never without a taskbar. If you switched with Elite...
- If you say no, nothing changes: you keep yours.
- If one of them came as a system package, Elite turns it off and shows you the command that removes it.
- If you miss one, install it again from extensions.gnome.org. Your settings for it are still there.
- On Ubuntu, install.sh over a very old Elite (0.1) works again. Since 1.0.0 it stopped half way at Wheelguard.
* Sun Dec 27 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 1.0.0-1
- Meet Everbar, our own panel, written from scratch for GNOME: one bar for your apps, windows and system menus, with live window previews. It does the work of Dash to Panel, Just Perfection, Deja Window and Extension List, and more: window snapping, a system monitor, keep awake and desktop icons.
- If you use any of those four, Elite asks once whether you want to switch. Say yes, and your settings move over, what you had turned off stays off, and the old extensions are removed. Elite keeps a copy of each, so one can come back. Say no, and nothing changes.
- Every module now comes as a signed package. The first login needs no internet and asks no questions, and updates of all seven come with your normal system updates.
- Elite no longer has pages for Dash to Panel, Just Perfection, Deja Window and Extension List. If you keep them, they go on working, and you change their settings in GNOME's Extensions app.
- Saved setups, restore points and computers that share one setup carry over to Everbar.
- If your computer missed Elite 0.9.4, run install.sh once more to get this version.
- The End key could stop a little past the end of a long list of settings on a busy computer. It now stops at the end.
* Sat Dec 26 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.9.4-1
- Elite is ready for Everbar, one extension of Dino's own that will do the work of Dash to Panel, Just Perfection, Deja Window and Extension List. This version only tells your system where Everbar's signed packages are, so that the next Elite can bring it. Nothing changes on your desktop yet.
- On Fedora, GNOME's Software could go on offering a version you had just gone back from, when you undid an update within seconds of installing it. Now it leaves that version out every time.
* Sat Dec 26 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.9.3-1
- Elite is ready for Everglass's new address. Everglass's updates will come from djshiye.github.io/everglass instead of djshiye.github.io/fedora-glass. Installing, updating, going back a version and removing work with whichever of the two answers, and every package must still be signed with the sam...
- A computer that missed the change gets Everglass's updates back when you run install.sh once more.
* Fri Dec 25 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.9.2-1
- Fedora Glass is now called Everglass, and Elite calls it that everywhere. It is the same module: your look, your settings, saved setups and restore points stay. Searching for the old name still finds it.
- New pictures and a new demo video, on a more colourful background.
- On Ubuntu, Elite no longer says it was installed from a package file when it is simply up to date.
- Everglass's move to its new package takes two updates on Fedora and Ubuntu. Updating in Elite does both at once.
- On Ubuntu, building Elite yourself with --from-source a second time no longer stops at Packages were downgraded.
* Fri Dec 25 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.9.1-1
- Elite is ready for Fedora Glass's next version, 2.0.0, whose package has a new name: everglass. It comes with your normal system updates, and your look and settings stay. Updates, going back a version, Check and repair, installing and removing Elite know the package under both names.
* Wed Dec 23 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.9.0-1
- Updating a very old Elite (0.1.0 to 0.1.5) works on every system: run install.sh again.
- On Ubuntu, install.sh works when you already have one of the modules, and when you run it twice.
- Building Elite yourself with --from-source works on Ubuntu, and on Arch such an Elite gets updates.
- On Arch, one of Elite's addresses being down no longer stops pacman -Syu for the whole system.
- Every page scrolls with the arrow keys, Page Up, Page Down, Home and End.
- A screen reader reads what each panel is about, once.
- The Overview shows one card for each cause, not one for each module.
- Searching for a module's name lists that module and its settings, not everything around it.
- A slow system no longer holds up the window. A page says Checking while Elite is still asking.
- Cancelling the password for an update is no longer shown as a failure.
- The documents say what Elite really does today: where the signing key is, what the first install and login do, and which extensions Elite ships itself (none).
- Removing Elite cleans up after itself. sh install.sh --remove turns its extensions off, turns what they replaced back on, and removes the ones Elite installed for you. Any you had before stay. If the removal fails, Elite is turned on again. By hand: elite setup --leave first.
- Installing Elite again brings your desktop back, with your settings, and what you had off still off.
- What stays the same through Elite 1.x(docs/STABILITY.md), in writing.
- On Arch, Elite says to wait when a system update brings a GNOME that it doesn't support yet.
- A page that says what to count on when GNOME changes, with the dates for GNOME 52.
- All ten modules are started together in a real GNOME on Fedora, Ubuntu and Arch every day.
- A troubleshooting page, a security policy, forms for reporting a problem, and this changelog.
- A plan for the day Elite's signing key is stolen or lost. Running install.sh once more moves a PC to the new key, and says so if that PC took a package from whoever else held the old one. How it goes(docs/SIGNING.md#stolen-or-lost-key).
- Elite asks for a minimum version of each module, so an old module is never left beside a newer Elite. Going back with Go back stops at that version.
* Tue Dec 22 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.5.0-1
- Undo a module's update: Go back on the Updates page or on the module's own page, or elite undo
- The turned-down version is skipped until a newer one is out, and your settings stay as they are
- Elite says so when a module stops working after its update, and offers the version you had
* Tue Dec 22 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.4.0-1
- Keep your computers the same: change a setting on one and the others follow, through a folder you already sync, also while Elite is closed
- The first time you choose whose setup they share; what comes in later is said in one line with Undo, and new menu commands wait for your yes
- Restore points: one is kept before changes from another computer come in, once a day at most
* Tue Dec 22 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.3.2-1
- Wide windows: a module's name and larger live preview stay in view beside its settings, and a page keeps your place when the window changes
- Live previews for Deja Window and Extension List, and buttons that take you to a group of settings
- Load a setup lists every command in full, and Undo afterwards brings everything back exactly
- Fedora Glass: what you do last counts, however quickly, and changing its settings while it is off no longer turns it on
* Mon Dec 21 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.3.1-1
- The Overview's picture of your desktop is much larger and fills the window
- The glass login screen is on from the first install, and Elite tells you if its safety check turns it off
- Check and repair finds extensions with empty or broken files and installs them again
* Mon Dec 21 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.3.0-1
- Check and repair: one button, or elite repair, finds what is missing, clashing or stopped and fixes it
- Restore points: Elite keeps your settings before each update, so you can go back to them
- What's new: each module's release notes inside the app
* Mon Dec 21 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.2.2-1
- Login setup runs again: GNOME skipped it, so upgrading to 0.2 could leave you without Dash to Panel, Just Perfection, Extension List and Deja Window
- Upgrading puts your own copies of those four back at login, with your settings
* Mon Dec 21 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.2.1-1
- App: picture choices, a screen-spot picker and quick picks for module settings, plus live previews for Just Perfection, Spawn, Clipperino and SoundMix
- Community extensions get your settings, an Install button, and real installed versions shown
* Sat Dec 19 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.2.0-1
- Elite is now a harness: each of Dino's modules (Fedora Glass, Tray Icons, SoundMix, Clipperino, Spawn, Wheelguard) installs and updates as its own package from its own repository
- Dash to Panel, Just Perfection, Extension List and Deja Window come from extensions.gnome.org, set up for each user
- Elite no longer ships any module: its package depends on the six, and upgrading moves their files over to them
* Sat Dec 19 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.1.6-1
- GNOME 50 (Fedora 44, Ubuntu 26.04) is no longer supported; Ubuntu 26.04 keeps Elite 0.1.5
- Adds the repositories of Elite's modules, so the next Elite can install each module as its own package
* Sat Dec 19 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.1.5-1
- Check for updates looks at the repository first, so it finds an update minutes after it is published
- Ready for one package per module that updates on its own: the dnf repository and apt pin accept them
* Fri Dec 18 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.1.4-1
- Clipperino 2.0.3: the history menu no longer lags when it opens
* Wed Dec 16 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.1.3-1
- SoundMix 0.1.1: Super+Shift+A is now its own default, plus popup and mixer fixes
* Wed Dec 16 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.1.2-1
- SoundMix, per-app volume in the top bar, as the tenth module (GNOME 51)
- Save your setup and Load a setup, to take your settings to your other computers
- Fixes from the December bug hunt, and a clean close of the app on busy machines
* Fri Dec 11 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.1.1-1
- Wheelguard 1.15.0: its service is now a Rust program, so the package is built per architecture
- Ubuntu 26.10 gets its own signed package and repository
* Thu Dec 10 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 0.1.0-1
- First package: the nine extensions, the Elite app, and Dino's settings as the defaults
