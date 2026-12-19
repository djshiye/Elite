# Elite for Fedora. Built from a `git archive` of the repository (prefix elite-<version>/);
# every module's source is in vendor/, so the build needs no network (mock and COPR included).

# The one source of truth for the version is the VERSION file. It is read when the spec is
# parsed (run rpmbuild from the repository root, or pass --define "elite_version X").
%{!?elite_version:%global elite_version %{lua:
local f = io.open("VERSION") or io.open(rpm.expand("%{_sourcedir}") .. "/VERSION")
assert(f, "no VERSION file: run rpmbuild from the repository root or define elite_version")
local v = f:read("*l"):gsub("%s", "")
f:close()
assert(v:match("^[0-9][0-9.]*$"), "VERSION must be digits and dots")
print(v)}}

# The GNOME Shell this build is for. Extension List ships one build per GNOME version, so the
# package depends on that major. Override with --define "shell_major 51".
%{!?shell_major:%global shell_major %(rpm -q --qf '%%{VERSION}' gnome-shell 2>/dev/null | cut -d. -f1)}

Name:           elite
Version:        %{elite_version}
Release:        1%{?dist}
Summary:        Dino's GNOME desktop in one package: ten extensions and the app to run them

License:        Apache-2.0 AND GPL-2.0-or-later AND GPL-3.0-or-later
URL:            https://github.com/djshiye/Elite
Source0:        %{name}-%{version}.tar.gz
# Built for the machine's own architecture: Wheelguard's service is a Rust program (since
# Wheelguard 1.15). The rest is architecture-independent. It is shipped stripped, so there is
# no debug package.
%global debug_package %{nil}

# gnome-shell tells the build which GNOME it is for (shell_major above)
BuildRequires:  gnome-shell
BuildRequires:  python3
BuildRequires:  glib2
BuildRequires:  glib2-devel
BuildRequires:  gettext
BuildRequires:  meson >= 1.10
BuildRequires:  sassc
BuildRequires:  ninja-build
# owners of the shared folders the file list below must not claim
BuildRequires:  hicolor-icon-theme
BuildRequires:  polkit
BuildRequires:  systemd
# Wheelguard's service (Rust), built offline from its vendored crate
BuildRequires:  cargo
BuildRequires:  rustc >= 1.93
BuildRequires:  gcc
%if %{shell_major} >= 51
# SoundMix (GNOME 51 only): its engine and mixer window are Rust, built offline from the crates
# vendored with it; the mixer is Qt 6 through cxx-qt, which needs a C++ compiler, qmake6 and
# Qt's development files. objdump checks the mixer uses Qt's public interface only.
BuildRequires:  gcc-c++
BuildRequires:  binutils
BuildRequires:  qt6-qtbase-devel
BuildRequires:  qt6-qtdeclarative-devel
%endif

# Elite replaces Dino's standalone packages of its parts, and the distro's own packages of
# the third-party ones, in the same transaction: never two copies of one extension. The
# Obsoletes are unversioned so a newer standalone build cannot come back while Elite is in.
Obsoletes:      fedora-glass
Obsoletes:      liquid-glass
Obsoletes:      trayicons
Obsoletes:      clipperino
Obsoletes:      clipped
Obsoletes:      spawn
Obsoletes:      gnome-shell-extension-spawn
Obsoletes:      wheelguard
Obsoletes:      soundmix
Obsoletes:      gnome-shell-extension-dash-to-panel
Obsoletes:      gnome-shell-extension-just-perfection
Obsoletes:      gnome-shell-extension-extension-list
Obsoletes:      gnome-shell-extension-deja-window
Provides:       fedora-glass
Provides:       liquid-glass
Provides:       trayicons
Provides:       clipperino
Provides:       clipped
Provides:       spawn
Provides:       gnome-shell-extension-spawn
Provides:       wheelguard
Provides:       soundmix
Provides:       gnome-shell-extension-dash-to-panel
Provides:       gnome-shell-extension-just-perfection
Provides:       gnome-shell-extension-extension-list
Provides:       gnome-shell-extension-deja-window

# No upper bound on GNOME: it would hold back a Fedora upgrade. A new GNOME major gets a
# rebuild (Extension List), and `elite` warns about an extension built for an older one.
Requires:       gnome-shell >= %{shell_major}
Requires:       glib2
Requires:       dconf
Requires:       python3
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita
# The Elite app (Qt Quick): Qt for Python, the QML modules it imports, Qt's Wayland client and
# xdg-shell plugins (a native Wayland window, never XWayland), the SVG plugins for its icons,
# and GNOME's interface font. Listed even where another package pulls them in today.
Requires:       python3-pyside6
Requires:       qt6-qtdeclarative
Requires:       qt6-qtwayland
Requires:       qt6-qtsvg
Requires:       adwaita-sans-fonts
# Spawn (gi://GMenu for its app list, gi://AccountsService for the user card,
# gi://GnomeDesktop and gi://Soup), listed rather than left to gnome-shell's own dependencies
Requires:       gnome-menus
Requires:       accountsservice-libs
Requires:       gnome-desktop4
Requires:       libsoup3
Requires:       gjs
# Fedora Glass (its own package's list)
Requires:       gnome-shell-extension-user-theme
Requires:       python3-pyside6
Requires:       /usr/bin/gresource
Requires:       /usr/bin/glib-compile-resources
Requires:       polkit
Requires:       util-linux-core
Requires:       /usr/bin/setsid
Requires:       /usr/bin/dbus-run-session
Recommends:     adw-gtk3-theme
Recommends:     kvantum
# Wheelguard
Requires:       python3-evdev
Requires:       hicolor-icon-theme
%if %{shell_major} >= 51
# SoundMix (GNOME 51 only): an audio server that speaks the PulseAudio protocol (PipeWire's or
# PulseAudio itself), the session bus its engine is started from, and the QML modules its mixer
# window loads (qt6-qtdeclarative, above). rpm finds the Qt libraries it links by itself.
Requires:       (pipewire-pulseaudio or pulseaudio)
Requires:       dbus
%endif

%description
Elite installs Dino's GNOME setup in one go: Fedora Glass, Dash to Panel, Just Perfection,
Spawn, Clipperino, Wheelguard, Extension List, Deja Window, Tray Icons and SoundMix (GNOME 51),
plus the Elite app to turn each one on or off, change its settings and keep it up to date.

Out of the box every extension starts with Dino's own settings. They are installed as
defaults, so your own changes stay yours and "Reset" goes back to them. At your first login
after installing, Elite turns the extensions on for you (once); log out and back in if they
do not show up straight away.

%prep
%autosetup -n %{name}-%{version}

%build
# Nothing here: tools/vendor.py builds each module straight into the tree in %%install.

%install
sh packaging/install-tree.sh %{buildroot} %{shell_major}
install -d %{buildroot}%{_docdir}/%{name} %{buildroot}%{_licensedir}/%{name}
install -pm644 README.md docs/INSTALL.md %{buildroot}%{_docdir}/%{name}/
install -pm644 LICENSE %{buildroot}%{_licensedir}/%{name}/
# The signed repository that `dnf upgrade` updates Elite from, and the public key its
# packages are signed with (docs/SIGNING.md). The key is a plain file, not configuration:
# a new key arrives with an update.
install -Dpm644 packaging/elite.repo %{buildroot}%{_sysconfdir}/yum.repos.d/elite.repo
# Dino's modules' own repositories, so the next Elite can install each module from there.
install -Dpm644 packaging/elite-modules.repo %{buildroot}%{_sysconfdir}/yum.repos.d/elite-modules.repo
install -Dpm644 packaging/RPM-GPG-KEY-elite %{buildroot}%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-elite
# The file list: every file the tree holds (what the app and service modules add varies with
# them), plus the folders that are Elite's own. Docs and licence are listed by hand in %%files.
(cd %{buildroot}
 find . \( -type f -o -type l \) ! -path './etc/*' ! -path '.%{_docdir}/%{name}/*' ! -path '.%{_licensedir}/%{name}/*' \
     | sed -e 's|^\.||' -e 's|.*|"&"|'
 # Files in /etc are configuration: your edits survive an upgrade. The signing key is not.
 find ./etc \( -type f -o -type l \) ! -path './etc/pki/rpm-gpg/*' | sed -e 's|^\.||' -e 's|.*|%%config(noreplace) "&"|'
 find ./etc/pki/rpm-gpg -type f | sed -e 's|^\.||' -e 's|.*|"&"|'
 # Folders: Elite owns every folder it adds that no installed package owns already
 # (BuildRequires below pull in the usual owners: filesystem, glib2, gnome-shell, hicolor,
 # polkit, systemd), so removing Elite leaves nothing behind.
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
# every installed extension is complete and carries no schemas/ of its own
n=0
for d in %{buildroot}%{_datadir}/gnome-shell/extensions/*/; do
    test -f "$d/metadata.json"; test -f "$d/extension.js"; test ! -e "$d/schemas"; n=$((n+1))
done
test "$n" -ge 8
glib-compile-schemas --strict --dry-run %{buildroot}%{_datadir}/glib-2.0/schemas

%post
# glib's file trigger compiles the schemas and the override.
if [ $1 -eq 1 ]; then
    %{_prefix}/lib/elite/elite-hooks post-install || :
else
    %{_prefix}/lib/elite/elite-hooks post-upgrade || :
fi

%preun
if [ $1 -eq 0 ]; then
    %{_prefix}/lib/elite/elite-hooks pre-remove || :
fi

# Taking over from standalone packages (they are Obsoleted above). Their removal scripts run
# in the same transaction, after Elite's files are in: Fedora Glass's undo helpers are guarded
# (packaging/elite-guard), and what they still switch off is switched back on here.
%triggerun -- wheelguard
# Wheelguard's %%postun deletes the mice you allowed; keep them.
r=%{_sysconfdir}/udev/rules.d/71-wheelguard-allowed-mice.rules
if [ -f "$r" ]; then install -Dpm644 "$r" %{_sharedstatedir}/elite/71-wheelguard-allowed-mice.rules || :; fi

%triggerpostun -- wheelguard
s=%{_sharedstatedir}/elite/71-wheelguard-allowed-mice.rules
r=%{_sysconfdir}/udev/rules.d/71-wheelguard-allowed-mice.rules
if [ -f "$s" ] && [ ! -e "$r" ]; then install -pm644 "$s" "$r" || :; fi
rm -f "$s"; rmdir %{_sharedstatedir}/elite 2>/dev/null || :
# Its %%preun turned its user service off for everyone: Elite's own steps turn it back on.
%{_prefix}/lib/elite/elite-hooks post-upgrade || :

%triggerpostun -- fedora-glass, liquid-glass
# Its %%preun turned the glass watcher off for everyone: Elite's own steps turn it back on.
%{_prefix}/lib/elite/elite-hooks post-upgrade || :

%files -f elite.files
%license %{_licensedir}/%{name}
%doc %{_docdir}/%{name}

%changelog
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
