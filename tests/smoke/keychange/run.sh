#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# A change of the signing key, rehearsed: what a PC does when the key that signs Elite and its seven
# modules is replaced (docs/SIGNING.md, "Stolen or lost key"). Two throwaway keys
# stand for the key before (A) and the new one (B); Dino's key is not touched.
#
# Run as root, from the repository root, inside a disposable Fedora 45, Ubuntu 26.10 or Arch system
# (a container or VM: it changes /etc/hosts, the certificates the system trusts and its packages):
#   tests/smoke/keychange/run.sh
#
# The seven packages here are stand-ins that bring what the real ones bring for this: the key file
# and the repository, at the same paths and with the same settings. They are signed the way
# packaging/elite-sign signs, and served on this machine under the name djshiye.github.io, so
# install.sh runs as it is, but for its three lines FPR, RETIRED and LAST.
#   1. a PC installs Elite while key A signs
#   2. key B takes over and the PC does nothing: nothing signed by B is taken
#   3. the PC runs the install command again: all seven move to B, and A is forgotten
#   4. somebody who holds A publishes a "newer" Elite on the site: the PC takes none of it
#   5. removing Elite leaves neither key behind, and a PC that never had Elite installs it with the
#      command as it is after the key change
#   6. once more, the hard way: the thief publishes a "newer" Wheelguard while A is still trusted, the
#      PC sees that update but does not install it, and when the PC moves to B the thief still holds
#      Wheelguard's site. The install command moves the rest, and does not call that finished
#   7. the worst case: the PC did install the thief's packages before it moved: a "newer" Elite that
#      brings a package Elite never had, a "newer" Wheelguard, and a Spawn with the very number of the
#      new key's release. A first run is stopped half way, when key A is gone already. The next one
#      still names every one, replaces them, and is not called finished while the package that Elite
#      never had is on the PC
#   8. the same, as the guide has it: the new key's releases have higher numbers than the thief's, so
#      a plain update would replace the thief's packages without a word. They are named all the same,
#      also while Wheelguard's site is away and while the PC holds packages back, the thief's
#      Wheelguard among them; and no run is called finished before the last of them is replaced
#   9. a PC with one module and no Elite, which also took the thief's, moves by hand, with the commands
#      of the guide, word for word; the install command then brings Elite and the rest
#  10. honest PCs, which are told of nobody else's package: one where somebody gave a single module
#      the new key by hand, and one where an old package was put back
# Each stand-in package also brings a note of who made it (/usr/share/elite-keychange/<name>).
# On Fedora the Software app's own updater (PackageKit) is asked as well: it keeps keys of its own.
# Exit status 0 when every check passes.
set -uo pipefail
umask 022
MODULES="fedora-glass trayicons soundmix clipperino spawn wheelguard everbar"
ADDR="${ELITE_KEYCHANGE_ADDR:-127.0.0.1}"      # where the stand-in site listens
WHO=installer
HOME_DIR=/home/$WHO
T=/srv/elite-keychange
LOG=$T/log
FAILED=0
HERE="$PWD"
export DEBIAN_FRONTEND=noninteractive
[ "$(id -u)" = 0 ] && [ -f install.sh ] && [ -f packaging/repo_index.py ] && [ -f docs/SIGNING.md ] \
  || { echo "run as root, from the root of the Elite repository" >&2; exit 2; }
. /etc/os-release
case " $ID ${ID_LIKE:-} " in
  *" fedora "*) SYSTEM=fedora; TOOLS="rpmbuild rpmsign createrepo_c pkcon dbus-daemon" ;;
  *" debian "*) SYSTEM=ubuntu; TOOLS="dpkg-deb update-ca-certificates" ;;
  *" arch "*)   SYSTEM=arch;   TOOLS="pacman-key tar xz trust" ;;
  *) echo "Fedora, Ubuntu or Arch, please" >&2; exit 2 ;;
esac
for tool in gpg openssl python3 curl sudo su $TOOLS; do
  command -v "$tool" >/dev/null || { echo "$tool is missing" >&2; exit 2; }
done
[ ! -e "$T" ] || { echo "$T is there already: this wants a fresh system" >&2; exit 2; }
mkdir -p "$T"

check() {   # WHAT COMMAND...
  local what="$1"; shift
  if "$@" > "$LOG" 2>&1; then echo "PASS  $what"; else
    echo "FAIL  $what"; tail -n 25 "$LOG" | sed 's/^/      /'; FAILED=$((FAILED + 1))
  fi
}
no() { ! "$@"; }

# ---- the eight packages, as their real ones are laid out ----------------------------------------
site()   { case "$1" in elite|elite-tools) echo Elite ;; soundmix) echo SoundMix ;; everbar) echo Everbar ;; *) echo "$1" ;; esac; }
title()  { case "$1" in elite) echo Elite ;; fedora-glass) echo "Everglass" ;; trayicons) echo "Tray Icons" ;;
           soundmix) echo SoundMix ;; clipperino) echo Clipperino ;; spawn) echo Spawn ;; wheelguard) echo Wheelguard ;;
           everbar) echo Everbar ;; esac; }
folder() {   # where a package's repository is on its site, for this system
  case "$SYSTEM:$1" in
    fedora:clipperino) echo rpm ;; fedora:*) echo rpms ;;
    ubuntu:elite|ubuntu:elite-tools) echo apt/gnome51 ;; ubuntu:*) echo apt ;;
    arch:*) echo arch ;;
  esac
}
rpm_key() { case "$1" in clipperino) echo djshiye-clipperino ;; *) echo "$1" ;; esac; }
apt_pin() { case "$1" in fedora-glass|trayicons|spawn|everbar) echo 'origin "djshiye.github.io"' ;; *) echo "release o=$(title "$1")" ;; esac; }
needs()  { [ "$1" != elite ] || echo "$MODULES"; }      # Elite depends on the seven
LAST=""; for n in elite $MODULES; do LAST="$LAST$n=1.0 "; done; LAST="${LAST% }"      # what Dino released under key A

# ---- two keys -----------------------------------------------------------------------------------
export GNUPGHOME="$T/gnupg"
mkdir -m700 "$GNUPGHOME"
for k in a b; do
  gpg -q --batch --passphrase '' --quick-gen-key "Elite rehearsal key $k <$k@example.invalid>" rsa4096 sign never 2> "$LOG" \
    || { cat "$LOG"; exit 1; }
  gpg --armor --export "$k@example.invalid" > "$T/key-$k.asc"
done
fpr() { gpg --with-colons --list-keys "$1@example.invalid" | awk -F: '/^fpr/ { print $10; exit }'; }
A="$(fpr a)" B="$(fpr b)"
echo "key before (A): $A"
echo "new key    (B): $B"
key_of() { gpg --with-colons --import-options show-only --import "$1" 2>/dev/null | awk -F: '/^fpr/ { print $10; exit }'; }

# ---- building and signing -----------------------------------------------------------------------
build() {   # NAME VERSION KEY(a|b) OUT-FOLDER [ALSO-NEEDS]: one package that brings that key, signed by it
  local n="$1" v="$2" k="$3" out="$4" also="${5:-}" f d dep url bare=""
  [ "$n" != elite-tools ] || bare=yes      # a package Elite never had: no key and no repository, only its note
  f="$(fpr "$k")"; d="$T/build"; rm -rf "$d"; mkdir -p "$d" "$out"
  url="https://djshiye.github.io/$(site "$n")/$(folder "$n")/"
  case "$SYSTEM" in
    fedora)
      if [ "$n" = elite ]; then grep -v '^#' "$HERE/packaging/elite.repo" > "$d/repo"; else
        printf '[%s]\nname=%s\nbaseurl=%s\nenabled=1\nincludepkgs=%s\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-%s\nmetadata_expire=1h\nskip_if_unavailable=True\n' \
          "$n" "$(title "$n")" "$url" "$n" "$(rpm_key "$n")" > "$d/repo"
      fi
      cp "$T/key-$k.asc" "$d/key"
      echo "$n $v $k" > "$d/made"
      {
        printf 'Name: %s\nVersion: %s\nRelease: 1\nSummary: stand-in\nLicense: Apache-2.0\nBuildArch: noarch\n' "$n" "$v"
        for dep in $(needs "$n") $also; do echo "Requires: $dep"; done
        printf '%%description\nA stand-in for the key change rehearsal.\n%%install\n'
        [ -n "$bare" ] || printf 'install -Dm644 %s %%{buildroot}/etc/pki/rpm-gpg/RPM-GPG-KEY-%s\n' "$d/key" "$(rpm_key "$n")"
        [ -n "$bare" ] || printf 'install -Dm644 %s %%{buildroot}/etc/yum.repos.d/%s.repo\n' "$d/repo" "$n"
        printf 'install -Dm644 %s %%{buildroot}/usr/share/elite-keychange/%s\n' "$d/made" "$n"
        printf '%%files\n'
        [ -n "$bare" ] || printf '%%config(noreplace) /etc/yum.repos.d/%s.repo\n/etc/pki/rpm-gpg/RPM-GPG-KEY-%s\n' "$n" "$(rpm_key "$n")"
        printf '/usr/share/elite-keychange/%s\n' "$n"
      } > "$d/x.spec"
      rpmbuild --quiet --define "_topdir $d/top" -bb "$d/x.spec" > "$LOG" 2>&1 || { cat "$LOG"; exit 1; }
      cp "$d"/top/RPMS/noarch/*.rpm "$out/"
      rpmsign --define "_openpgp_sign_id $f" --define "_gpg_name $f" --addsign "$out/$n-$v-1.noarch.rpm" > "$LOG" 2>&1 \
        || { cat "$LOG"; exit 1; } ;;
    ubuntu)
      mkdir -p "$d/DEBIAN" "$d/usr/share/elite-keychange"
      echo "$n $v $k" > "$d/usr/share/elite-keychange/$n"
      printf 'Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: nobody <nobody@example.invalid>\n' "$n" "$v" > "$d/DEBIAN/control"
      dep="$(needs "$n")${also:+ $also}"; dep="${dep# }"
      [ -z "$dep" ] || echo "Depends: ${dep// /, }" >> "$d/DEBIAN/control"
      echo "Description: a stand-in for the key change rehearsal" >> "$d/DEBIAN/control"
      if [ -z "$bare" ]; then
        mkdir -p "$d/usr/share/keyrings" "$d/etc/apt/sources.list.d" "$d/etc/apt/preferences.d"
        cp "$T/key-$k.asc" "$d/usr/share/keyrings/$n.asc"
        printf 'Types: deb\nURIs: %s\nSuites: ./\nSigned-By: /usr/share/keyrings/%s.asc\n' "$url" "$n" > "$d/etc/apt/sources.list.d/$n.sources"
        printf 'Package: *\nPin: %s\nPin-Priority: -1\n\nPackage: %s\nPin: %s\nPin-Priority: 500\n' \
          "$(apt_pin "$n")" "$([ "$n" = elite ] && echo 'elite elite-*' || echo "$n")" "$(apt_pin "$n")" > "$d/etc/apt/preferences.d/$n.pref"
      fi
      dpkg-deb -Zxz --root-owner-group -b "$d" "$out/${n}_${v}_all.deb" > /dev/null ;;
    arch)
      mkdir -p "$d/usr/share/elite-keychange"
      echo "$n $v $k" > "$d/usr/share/elite-keychange/$n"
      printf 'pkgname = %s\npkgbase = %s\npkgver = %s-1\npkgdesc = stand-in\nbuilddate = %s\nsize = 4096\narch = any\n' \
        "$n" "$n" "$v" "$(date +%s)" > "$d/.PKGINFO"
      for dep in $(needs "$n") $also; do echo "depend = $dep" >> "$d/.PKGINFO"; done
      if [ "$n" = elite ]; then   # the real package's own copies of the package lists (pacman.conf's second server)
        install -Dm755 "$HERE/packaging/arch/keep-repo-lists.sh" "$d/usr/share/elite/keep-repo-lists.sh"
        install -Dm644 "$HERE/packaging/arch/elite-keep-repo-lists.hook" "$d/usr/share/libalpm/hooks/elite-keep-repo-lists.hook"
      fi
      (cd "$d" && tar --owner=0 --group=0 -cJf "$out/$n-$v-1-any.pkg.tar.xz" .PKGINFO usr)
      gpg -q --batch --yes -u "$f" --digest-algo SHA512 --detach-sign -o "$out/$n-$v-1-any.pkg.tar.xz.sig" "$out/$n-$v-1-any.pkg.tar.xz" ;;
  esac
}

index() {   # PACKAGE FOLDER KEY: that repository's list of what the folder holds, signed by the key
  local n="$1" r="$2" f
  f="$(fpr "$3")"
  case "$SYSTEM" in
    fedora)
      createrepo_c --quiet "$r"
      gpg -q --batch --yes -u "$f" --armor --detach-sign "$r/repodata/repomd.xml" ;;
    ubuntu)
      python3 -I "$HERE/packaging/repo_index.py" apt "$r"
      sed -i -e "s/^Origin: .*/Origin: $(title "$n")/" -e "s/^Label: .*/Label: $(title "$n")/" "$r/Release"
      gpg -q --batch --yes -u "$f" --digest-algo SHA512 --clearsign -o "$r/InRelease" "$r/Release"
      gpg -q --batch --yes -u "$f" --digest-algo SHA512 --armor --detach-sign -o "$r/Release.gpg" "$r/Release" ;;
    arch)
      python3 -I "$HERE/packaging/repo_index.py" arch "$r" "$n"
      gpg -q --batch --yes -u "$f" --digest-algo SHA512 --detach-sign -o "$r/$n.db.sig" "$r/$n.db" ;;
  esac || { echo "could not publish $n"; exit 1; }
}
publish() {   # NAME VERSION KEY: the whole site as it is while KEY signs and VERSION is the newest
  local name="$1" v="$2" k="$3" n r
  for n in elite $MODULES; do
    r="$T/$name/$(site "$n")/$(folder "$n")"
    build "$n" "$v" "$k" "$r"
    index "$n" "$r" "$k"
  done
  cp "$T/key-$k.asc" "$T/$name/Elite/RPM-GPG-KEY-elite"     # what install.sh downloads, and checks
  chmod -R a+rX "$T/$name"
}
switch() {   # NAME: the site now shows that state, with today's dates
  sleep 1.1
  python3 -I -c 'import os, sys
for folder, _, files in os.walk(sys.argv[1]):   # (the dates: package tools ask only for what is newer)
    for name in files:
        os.utime(os.path.join(folder, name))' "$T/$1"
  ln -sfn "$1" "$T/site"
}

echo "== getting ready"
publish before 1.0 a
publish after 2.0 b
publish thief 3.0 a
publish forged 2.0 a                           # the thief's as well, with the number of the new key's release
publish later 4.0 b                            # the new key's releases as the guide has them: above the thief's
for state in before:stolen after:mixed; do     # the same two, but the thief holds Wheelguard's site
  mkdir "$T/${state#*:}"
  for d in "$T/${state%:*}"/*; do
    case "${d##*/}" in wheelguard) ;; spawn) [ "$state" = before:stolen ] || cp -R "$d" "$T/${state#*:}/" ;; *) cp -R "$d" "$T/${state#*:}/" ;; esac
  done
  cp -R "$T/thief/wheelguard" "$T/${state#*:}/"
done
cp -R "$T/forged/spawn" "$T/stolen/"           # while A is trusted, the thief also offers that Spawn,
r="$T/stolen/Elite/$(folder elite)"            # and an Elite that brings along a package Elite never had
build elite 3.0 a "$r" elite-tools
build elite-tools 1.0 a "$r"
index elite "$r" a
chmod -R a+rX "$T/stolen"
switch before

# The site, on this machine: the name, a certificate this system trusts, and a small web server.
openssl req -x509 -newkey rsa:2048 -nodes -days 3 -subj "/CN=Elite key change rehearsal" \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign" \
  -keyout "$T/ca.key" -out "$T/ca.crt" 2> /dev/null
openssl req -newkey rsa:2048 -nodes -subj "/CN=djshiye.github.io" -keyout "$T/site.key" -out "$T/site.csr" 2> /dev/null
printf 'subjectAltName=DNS:djshiye.github.io\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n' > "$T/site.ext"
openssl x509 -req -in "$T/site.csr" -CA "$T/ca.crt" -CAkey "$T/ca.key" -CAcreateserial -days 3 \
  -extfile "$T/site.ext" -out "$T/site.crt" 2> /dev/null || { echo "no certificate"; exit 1; }
case "$SYSTEM" in
  fedora) cp "$T/ca.crt" /etc/pki/ca-trust/source/anchors/elite-keychange.crt && update-ca-trust ;;
  ubuntu) mkdir -p /usr/local/share/ca-certificates && cp "$T/ca.crt" /usr/local/share/ca-certificates/elite-keychange.crt \
            && update-ca-certificates > /dev/null 2>&1
          echo 'Acquire::https::Proxy::djshiye.github.io "DIRECT";' > /etc/apt/apt.conf.d/99elite-keychange ;;
  arch)   trust anchor "$T/ca.crt" ;;
esac || { echo "the certificate could not be trusted"; exit 1; }
echo "$ADDR djshiye.github.io" >> /etc/hosts
export no_proxy="djshiye.github.io${no_proxy:+,$no_proxy}"
cat > "$T/serve.py" <<'PY'
import functools, http.server, ssl, sys
addr, root, cert, key, log, away = sys.argv[1:7]
class Quiet(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"      # apt sends several requests down one connection,
    def send_head(self):               # a part of the site that is away answers as a site that is down does
        with open(away) as f:
            gone = f.read().strip()
        if gone and self.path.startswith(gone):
            self.send_error(503, "Service Unavailable")
            return None
        return super().send_head()
    def send_error(self, code, message=None, explain=None):     # and goes on after a "not found", as on the real site
        body = b"" if self.command == "HEAD" else b"not here\n"
        self.send_response(code, message)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, fmt, *args):
        with open(log, "a") as f:
            f.write(fmt % args + "\n")
server = http.server.ThreadingHTTPServer((addr, 443), functools.partial(Quiet, directory=root))
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(cert, key)
server.socket = ctx.wrap_socket(server.socket, server_side=True)
server.serve_forever()
PY
: > "$T/away"
python3 -I "$T/serve.py" "$ADDR" "$T/site" "$T/site.crt" "$T/site.key" "$T/served.log" "$T/away" &
SERVER=$!
BUS=""
if [ "$SYSTEM" = fedora ]; then     # a system bus: it starts PackageKit when pkcon asks for it
  mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
  BUS="$(dbus-daemon --system --fork --print-pid)" || { echo "no system bus"; exit 1; }
  # Fedora's own package lists are no part of this, and nothing here comes from them. dnf would ask Fedora's servers
  # for them dozens of times (--refresh), and each time they are slow a check here fails for it.
  mapfile -t off < <(dnf repolist --enabled --json 2>/dev/null | python3 -I -c 'import json, sys
for r in json.load(sys.stdin):
    print(r["id"] + ".enabled=0")')
  [ "${#off[@]}" -gt 0 ] && dnf config-manager setopt "${off[@]}" > "$LOG" 2>&1 && [ -z "$(dnf repolist --enabled 2>/dev/null)" ] \
    || { echo "Fedora's own package lists could not be turned off"; cat "$LOG"; exit 1; }
fi
# shellcheck disable=SC2086
trap 'pkill -x packagekitd 2>/dev/null; kill "$SERVER" $BUS 2>/dev/null' EXIT
for _ in 1 2 3 4 5 6 7 8 9 10; do
  curl -fsS -o /dev/null https://djshiye.github.io/Elite/RPM-GPG-KEY-elite 2> "$LOG" && break
  sleep 0.5
done
[ "$(curl -fsS https://djshiye.github.io/Elite/RPM-GPG-KEY-elite 2> "$LOG")" = "$(cat "$T/key-a.asc")" ] \
  || { echo "the stand-in site does not answer"; cat "$LOG"; exit 1; }

# A person who may use sudo (Return is the answer to every question), and a GNOME 51 to find.
id "$WHO" >/dev/null 2>&1 || useradd -m -s /bin/bash "$WHO"
printf '%s ALL=(ALL) NOPASSWD: ALL\nDefaults env_keep += "https_proxy no_proxy DEBIAN_FRONTEND"\n' "$WHO" > /etc/sudoers.d/elite-keychange-test
chmod 440 /etc/sudoers.d/elite-keychange-test
as() { su "$WHO" -c "unset GNUPGHOME; cd $HOME_DIR && $1" < <(yes ''); }      # (the rehearsal's keys are not theirs)
# A sudo that refuses the step named in $T/refuse (a part of its command line), as a wrong password would.
mkdir -p "$HOME_DIR/bin"
cat > "$HOME_DIR/bin/sudo" <<SUDO
#!/bin/sh
if [ -s $T/refuse ]; then
  case " \$* " in *"\$(cat $T/refuse)"*) echo "\$*" >> $T/refused; echo "sudo: refused (the rehearsal says so)" >&2; exit 1 ;; esac
fi
exec "$(command -v sudo)" "\$@"
SUDO
chmod 755 "$HOME_DIR/bin/sudo"
: > "$T/refuse"; : > "$T/refused"; chmod 666 "$T/refused"
command -v gnome-shell >/dev/null || { printf '#!/bin/sh\necho "GNOME Shell 51.0"\n' > /usr/local/bin/gnome-shell; chmod 755 /usr/local/bin/gnome-shell; }
[ "$SYSTEM" != arch ] || [ -d /etc/pacman.d/gnupg ] || pacman-key --init > /dev/null 2>&1

# install.sh as it is, but for the key it trusts, the keys it retires, and the last versions under those.
script() {   # FILE TRUSTED RETIRED LAST
  [ "$(grep -c '^FPR="[0-9A-F]*"$' install.sh)" = 1 ] && [ "$(grep -c '^RETIRED="[0-9A-F ]*"$' install.sh)" = 1 ] \
    && [ "$(grep -c '^LAST="[a-z0-9.= -]*"$' install.sh)" = 1 ] \
    || { echo "install.sh has no FPR, RETIRED and LAST lines of its own"; exit 1; }
  sed -e "s/^FPR=.*/FPR=\"$2\"/" -e "s/^RETIRED=.*/RETIRED=\"$3\"/" -e "s/^LAST=.*/LAST=\"$4\"/" install.sh > "$HOME_DIR/$1"
  chown "$WHO:" "$HOME_DIR/$1"
}
script install-before.sh "$A" "" ""
script install-after.sh "$B" "$A" "$LAST"

# ---- what the checks look at ---------------------------------------------------------------------
installed() {   # PACKAGE: its version
  case "$SYSTEM" in
    fedora) rpm -q "$1" > /dev/null 2>&1 && rpm -q --qf '%{VERSION}\n' "$1" ;;
    ubuntu) dpkg-query -W -f='${db:Status-Status} ${Version}\n' "$1" 2>/dev/null | sed -n 's/^installed //p' | grep . ;;
    arch)   pacman -Q "$1" 2>/dev/null | cut -d' ' -f2 | cut -d- -f1 | grep . ;;
  esac
}
all_are() {   # VERSION ("" = not installed)
  local p got bad=0
  for p in elite $MODULES; do
    got="$(installed "$p" || :)"
    [ "$got" = "$1" ] || { echo "$p is '${got:-not installed}', not '$1'"; bad=1; }
  done
  return $bad
}
update_system() {
  case "$SYSTEM" in
    fedora) dnf upgrade -y --refresh --setopt=install_weak_deps=False ;;
    ubuntu) apt-get update -o Acquire::Retries=0 && apt-get upgrade -y --with-new-pkgs ;;
    arch)   pacman -Syu --noconfirm ;;
  esac
}
update_without_a_word() {   # the update ends well, and no repository was skipped or complained about
  update_system > "$T/update.log" 2>&1 || { cat "$T/update.log"; return 1; }
  ! grep -Ei 'signature|NO_PUBKEY|unknown trust|not signed|verification|^[WE]:' "$T/update.log"
}
install_with() {   # SCRIPT [OPTION]: the install command, as the person; what it said is in $T/said
  as "sh $1 ${2:-}" > "$T/said" 2>&1 || { cat "$T/said"; return 1; }
}
key_files() {   # each package's own copy of the key
  local n
  for n in elite $MODULES; do
    case "$SYSTEM" in
      fedora) echo "/etc/pki/rpm-gpg/RPM-GPG-KEY-$(rpm_key "$n")" ;;
      ubuntu) echo "/usr/share/keyrings/$n.asc" ;;
    esac
  done
}
trusted() {   # every fingerprint this PC's package tools trust for Elite's repositories, one to a line
  local f
  for f in $(key_files); do [ ! -f "$f" ] || key_of "$f"; done
  case "$SYSTEM" in
    fedora) rpmkeys --list | awk '{ print toupper($1) }'
            for f in /var/cache/libdnf5/*/pubring/*.pub /var/cache/PackageKit/*/metadata/*/pubring/*.pub \
                     "$HOME_DIR"/.cache/libdnf5/*/pubring/*.pub; do [ ! -f "$f" ] || key_of "$f"; done ;;
    arch)   gpg --homedir /etc/pacman.d/gnupg --with-colons --list-keys 2>/dev/null | awk -F: '/^fpr/ { print $10 }' ;;
  esac
}
knows()     { grep -qx "$1" <<< "$(trusted)"; }
kept_from() {   # KEY: something this PC keeps that the key signed (a package list, or a downloaded package)
  local f found=1
  case "$SYSTEM" in
    fedora) for f in /var/cache/libdnf5/*/repodata/repomd.xml /var/cache/PackageKit/*/metadata/*/repodata/repomd.xml \
                     "$HOME_DIR"/.cache/libdnf5/*/repodata/repomd.xml; do
              [ -f "$f.asc" ] && grep -q "VALIDSIG $1" <<< "$(gpg --status-fd 1 --verify "$f.asc" "$f" 2>/dev/null)" && { echo "$f"; found=0; }
            done ;;
    ubuntu) for f in /var/lib/apt/lists/djshiye.github.io_*InRelease; do
              [ -f "$f" ] && grep -q "VALIDSIG $1" <<< "$(gpg --status-fd 1 --verify "$f" 2>/dev/null)" && { echo "$f"; found=0; }
            done ;;
    # (Not pacman's own folder of lists: it leaves a list there that it has just refused.)
    arch)   for f in /var/lib/elite/arch/*/*.db /var/cache/pacman/pkg/*.pkg.tar.xz; do
              [ -f "$f.sig" ] && grep -q "VALIDSIG $1" <<< "$(gpg --status-fd 1 --verify "$f.sig" "$f" 2>/dev/null)" && { echo "$f"; found=0; }
            done ;;
  esac
  return $found
}
fresh_pc() {   # a new PC has nothing from the parts before: apt holds on to the newest package lists it has seen
  case "$SYSTEM" in      # (and would take the first ones for old), and pacman to the packages it has downloaded
    ubuntu) rm -f /var/lib/apt/lists/djshiye.github.io_* ;;
    arch)   rm -f /var/cache/pacman/pkg/*-any.pkg.tar.xz /var/cache/pacman/pkg/*-any.pkg.tar.xz.sig ;;
  esac
}
software_app() {   # Fedora: what the Software app's updater is offered now, to $T/software.log
  pkcon -p refresh force > "$T/software.log" 2>&1      # (it ends badly when a repository is refused, and with
  pkcon -p get-updates >> "$T/software.log" 2>&1       # nothing to update: neither says that it is not there)
  pkcon -p resolve bash > "$T/software-there.log" 2>&1 || { echo "the Software app's updater does not answer"; cat "$T/software.log" "$T/software-there.log"; return 1; }
}
software_offers() { software_app && grep -q "$1" "$T/software.log"; }      # WHAT, as a pattern
software_offers_no() { software_app && ! grep -q "$1" "$T/software.log"; }
refused() {   # STEP: the install command with that step of it refused. It has to stop, and must not call it done
  echo "$1" > "$T/refuse"; : > "$T/refused"
  as "PATH=$HOME_DIR/bin:\$PATH sh install-after.sh" > "$T/said" 2>&1; local status=$?
  : > "$T/refuse"
  [ -s "$T/refused" ] && [ "$status" != 0 ] && ! grep -q "Elite is installed" "$T/said" \
    || { echo "status $status, refused: $(cat "$T/refused")"; cat "$T/said"; return 1; }
}
not_done() {   # the install command, which must end badly and must not call it done; what it said is in $T/said
  as "sh install-after.sh" > "$T/said" 2>&1; local status=$?
  [ "$status" != 0 ] && ! grep -q "Elite is installed" "$T/said" || { echo "status $status"; cat "$T/said"; return 1; }
}
says() { grep -Eq "$1" "$T/said" || { cat "$T/said"; return 1; }; }      # PATTERN: the install command said so
quiet() {   # the install command warned of nothing
  ! grep -Eq "Careful|Also on this PC|Not finished|Not checked" "$T/said" || { cat "$T/said"; return 1; }
}
made() { cat "/usr/share/elite-keychange/$1" 2>/dev/null; }      # NAME: "name version key", as its package says
all_made() {   # VERSION KEY: every one of the seven is that version, as that key's package
  local p bad=0
  for p in elite $MODULES; do
    [ "$(made "$p")" = "$p $1 $2" ] || { echo "$p is '$(made "$p")', not '$p $1 $2'"; bad=1; }
  done
  return $bad
}
hold() {   # PACKAGE on|off: the PC holds that package back, the way each system has for it
  case "$SYSTEM:$2" in
    fedora:on)  dnf versionlock add "$1" ;;
    fedora:off) dnf versionlock delete "$1" ;;
    ubuntu:on)  apt-mark hold "$1" ;;
    ubuntu:off) apt-mark unhold "$1" ;;
    arch:on)    sed -i "/^\[options\]/a IgnorePkg = $1" /etc/pacman.conf && grep -qx "IgnorePkg = $1" /etc/pacman.conf ;;
    arch:off)   sed -i "/^IgnorePkg = $1\$/d" /etc/pacman.conf && ! grep -qx "IgnorePkg = $1" /etc/pacman.conf ;;
  esac
}
drop() {   # PACKAGE: taken off this PC, the plain way
  case "$SYSTEM" in
    fedora) dnf remove -y "$1" ;;
    ubuntu) apt-get purge -y "$1" ;;
    arch)   pacman -R --noconfirm "$1" ;;
  esac
}
case "$SYSTEM" in      # the steps that fetch the package lists and install the packages, to refuse them
  fedora) fetch_step="dnf install" install_step="dnf upgrade" ;;
  ubuntu) fetch_step="apt-get update" install_step="apt-get install" ;;
  arch)   fetch_step="pacman -Syu" install_step="pacman -S " ;;
esac

echo "== 1. a PC installs Elite while key A signs"
check "the install command installs Elite and its seven modules" install_with install-before.sh
check "all seven are version 1.0" all_are 1.0
check "it speaks of no key change" no grep -q "signing key was replaced" "$T/said"
check "this PC trusts key A" knows "$A"
check "the system update works, without a word about a signature" update_without_a_word
if [ "$SYSTEM" = fedora ]; then      # two more sets of keys and lists: the user's own dnf cache, and the Software app's
  as "dnf makecache -y --refresh" > /dev/null 2>&1 || :
  software_app
  in_software_app() { [ -n "$(ls /var/cache/PackageKit/*/metadata/wheelguard-*/pubring/*.pub 2>/dev/null)" ] || { cat "$T/software.log"; return 1; }; }
  check "the Software app's updater has taken key A in as well" in_software_app
fi
check "this PC keeps package lists or packages that A signed" kept_from "$A"

echo "== 2. key B takes over, and the PC does nothing"
switch after
update_system > "$T/update.log" 2>&1; status=$?
stopped() { [ "$status" != 0 ] && grep -qi signature "$T/update.log" || { cat "$T/update.log"; return 1; }; }
went_on() { [ "$status" = 0 ] || { cat "$T/update.log"; return 1; }; }
case "$SYSTEM" in
  arch) check "pacman stops the whole system update, and says why" stopped ;;
  *)    check "the rest of the system still updates" went_on ;;
esac
check "nothing that B signed was taken: all seven are still 1.0" all_are 1.0

echo "== 3. the PC runs the install command again"
case "$SYSTEM" in fedora) step="rpmkeys --delete" ;; ubuntu) step="install -m644" ;; arch) step="pacman-key --delete" ;; esac
check "with the password refused at the start, it stops" refused " true "
check "and nothing has changed: all seven are 1.0" all_are 1.0
check "and this PC trusts key A as before" knows "$A"
check "when the step that takes key A away is refused, it stops and does not call it done" refused "$step"
check "it does not say that the key was replaced" no grep -q "trusts the new key only" "$T/said"
check "this PC still trusts key A then" knows "$A"
check "the install command ends well" install_with install-after.sh
check "it says that the key was replaced" grep -q "signing key was replaced" "$T/said"
check "it warns of nothing: no package here was anybody else's" quiet
check "all seven are version 2.0, each the package that B signed" all_made 2.0 b
check "this PC trusts key B" knows "$B"
check "this PC no longer trusts key A anywhere" no knows "$A"
check "it keeps nothing that A signed" no kept_from "$A"
check "the system update works, without a word about a signature" update_without_a_word
check "the install command once more ends well" install_with install-after.sh
check "this time it speaks of no key change" no grep -q "signing key was replaced" "$T/said"
check "and warns of nothing" quiet
check "all seven are still version 2.0" all_are 2.0

echo "== 4. somebody who holds key A publishes a newer Elite on the site"
switch thief
by_name() {   # asks for the thief's Elite outright; what the package tool said is in $T/by-name.log
  case "$SYSTEM" in
    fedora) dnf install -y --refresh elite-3.0 ;;
    ubuntu) apt-get update; apt-get install -y elite=3.0 ;;
    arch)   pacman -Sy --noconfirm elite ;;
  esac > "$T/by-name.log" 2>&1
}
update_system > "$T/update.log" 2>&1 || :
check "the system update installs none of it: all seven are still 2.0" all_are 2.0
check "asked for by name, it is refused too" no by_name
check "and the reason given is its signature" grep -Eqi 'signature|NO_PUBKEY|not signed' "$T/by-name.log"
[ "$SYSTEM" != fedora ] || check "the Software app's updater is offered none of it" software_offers_no '3\.0'
check "all seven are still 2.0" all_are 2.0
check "this PC still does not trust key A" no knows "$A"
switch after
check "with the right site back, the system update works again" update_without_a_word
check "all seven are still version 2.0" all_are 2.0

echo "== 5. removing Elite, and a first install after the key change"
check "the install command removes Elite and its modules" install_with install-after.sh --remove
check "all seven are gone" all_are ""
left_behind() {   # a key file of a package, or a key the package tools still hold
  local f
  for f in $(key_files); do [ ! -e "$f" ] || { echo "$f"; return 0; }; done
  case "$SYSTEM" in
    fedora) rpmkeys --list | grep -Ei "^($A|$B) " && return 0
            for f in /var/cache/libdnf5/*/pubring/*.pub /var/cache/PackageKit/*/metadata/*/pubring/*.pub \
                     "$HOME_DIR"/.cache/libdnf5/*/pubring/*.pub; do
              [ -f "$f" ] && grep -qxE "$A|$B" <<< "$(key_of "$f")" && { echo "$f"; return 0; }
            done
            return 1 ;;
    ubuntu) return 1 ;;
    arch)   gpg --homedir /etc/pacman.d/gnupg --with-colons --list-keys 2>/dev/null | grep -E ":($A|$B):" ;;
  esac
}
check "neither key is left behind" no left_behind
fresh_pc
check "a PC that never had Elite installs it with the command as it is after the key change" install_with install-after.sh
check "all seven are version 2.0, each the package that B signed" all_made 2.0 b
check "it warns of nothing, and speaks of no key change" eval 'quiet && ! grep -q "signing key was replaced" "$T/said"'
check "this PC trusts key B, and not key A" eval 'knows "$B" && ! knows "$A"'
check "the install command once more ends well, and warns of nothing" eval 'install_with install-after.sh && quiet'
check "the system update works, without a word about a signature" update_without_a_word
check "and Elite is removed again" install_with install-after.sh --remove
check "all seven are gone" all_are ""

echo "== 6. once more: the thief gets there first, and still holds Wheelguard's site"
fresh_pc
switch before
check "the install command installs everything again, while key A signs" install_with install-before.sh
check "all seven are version 1.0" all_are 1.0
switch stolen
case "$SYSTEM" in      # the PC looks for updates, as it does by itself every day. It still trusts A.
  fedora) dnf makecache -y --refresh > "$T/look.log" 2>&1; as "dnf makecache -y --refresh" >> "$T/look.log" 2>&1 ;;
  ubuntu) apt-get update > "$T/look.log" 2>&1 ;;
  arch)   pacman -Sy --noconfirm > "$T/look.log" 2>&1 ;;
esac
offered() {   # PACKAGE: the newest version this PC knows of
  case "$SYSTEM" in
    fedora) dnf -C repoquery --latest-limit=1 --queryformat '%{version}\n' "$1" 2>/dev/null ;;
    ubuntu) apt-cache policy "$1" | awk '/Candidate:/ { print $2 }' ;;
    arch)   pacman -Si "$1" 2>/dev/null | awk '/^Version/ { sub(/-.*/, "", $3); print $3 }' ;;
  esac
}
thiefs_offered() { [ "$(offered wheelguard)" = 3.0 ] || { echo "offered: $(offered wheelguard)"; cat "$T/look.log"; return 1; }; }
none_is_3() { local p; for p in elite $MODULES; do [ "$(installed "$p" || :)" != 3.0 ] || { echo "$p is 3.0"; return 1; }; done; }
check "this PC is now offered the thief's Wheelguard 3.0, and would take it" thiefs_offered
[ "$SYSTEM" != fedora ] || check "and so is the Software app's updater" software_offers 'wheelguard-3\.0'
switch mixed
check "when the step that fetches the package lists is refused, it stops and does not call it done" refused "$fetch_step"
check "the install command does not call this finished" not_done
echo "      (its last line: $(tail -n 1 "$T/said" | sed 's/\x1b\[[0-9;]*m//g' | cut -c1-110))"
case "$SYSTEM" in      # dnf goes on without that repository; apt and pacman stop, and say which one it is
  fedora) check "it moves the rest, and names Wheelguard as still a package from before the key was replaced" says "Not finished:.* wheelguard" ;;
  *)      check "what stopped it names Wheelguard's repository" says "wheelguard" ;;
esac
check "nothing of the thief's is installed" none_is_3
check "this PC no longer trusts key A anywhere" no knows "$A"
check "it keeps nothing that A signed" no kept_from "$A"
update_system > "$T/update.log" 2>&1 || :
check "a system update takes nothing of the thief's either" none_is_3
[ "$SYSTEM" != fedora ] || check "the Software app's updater is no longer offered the thief's Wheelguard" software_offers_no '3\.0'
switch after
check "once the site is right again, the install command ends well" install_with install-after.sh
check "and warns of nothing: nothing of the thief's was ever installed here" quiet
check "all seven are version 2.0, each the package that B signed" all_made 2.0 b
check "this PC trusts key B" knows "$B"
check "this PC does not trust key A" no knows "$A"
check "the system update works, without a word about a signature" update_without_a_word

echo "== 7. the worst case: this PC installed the thief's packages before it moved"
check "Elite and its modules are removed again" install_with install-after.sh --remove
fresh_pc
switch before
check "the install command installs everything again, while key A signs" install_with install-before.sh
switch stolen
update_system > "$T/update.log" 2>&1 || :
took_the_thiefs() {   # what the system update brought while this PC trusted key A
  [ "$(made elite)" = "elite 3.0 a" ] && [ "$(made elite-tools)" = "elite-tools 1.0 a" ] \
    && [ "$(made wheelguard)" = "wheelguard 3.0 a" ] && [ "$(made spawn)" = "spawn 2.0 a" ] \
    || { cat /usr/share/elite-keychange/*; cat "$T/update.log"; return 1; }
}
check "the system update has installed the thief's Elite 3.0 with a package Elite never had, Wheelguard 3.0, and a Spawn 2.0" took_the_thiefs
switch after
named() {   # WORDS-BEFORE: that line of what it said names Elite, Spawn and Wheelguard, and none of the other five
  local line
  line="$(grep -E "$1" "$T/said")" || { cat "$T/said"; return 1; }
  grep -q ' elite' <<< "$line" && grep -q ' spawn' <<< "$line" && grep -q ' wheelguard' <<< "$line" \
    && ! grep -Eq ' (fedora-glass|trayicons|soundmix|clipperino|everbar)' <<< "$line" || { echo "$line"; return 1; }
}
check "a first run that is stopped when it fetches the package lists does not call it done" refused "$fetch_step"
check "before it changed anything, it said which three were never Elite's releases" named "Careful: this PC has a version of"
check "and that a package is here which Elite never had" says "Careful: this PC has a package that is not Elite's.* elite-tools"
check "by now this PC no longer trusts key A anywhere" no knows "$A"
check "the next run does not call it done: the package that Elite never had is still here" not_done
check "it still says which three were never Elite's releases, though key A is gone from this PC" named "Careful: when this command ran before, it found a version of"
check "and again at the end" named "Careful: a version of"
check "it names the package that Elite never had, and how to take it off" \
  eval 'says "Also on this PC, and not a package of Elite.s:.* elite-tools" && says "^  sudo (dnf remove|apt-get purge|pacman -R) elite-tools\$"'
check "all seven are version 2.0, each the package that B signed: also Spawn, whose number the thief had copied" all_made 2.0 b
check "this PC no longer trusts key A anywhere" no knows "$A"
check "it keeps nothing that A signed" no kept_from "$A"
check "the system update works, without a word about a signature" update_without_a_word
check "run once more, it is still not called done while that package is here" not_done
check "the package that Elite never had is taken off, as it said" drop elite-tools
check "then the install command ends well" install_with install-after.sh
check "and run after that, it warns of nothing" eval 'install_with install-after.sh && quiet'

echo "== 8. the same, as the guide has it: the new key's releases have higher numbers than the thief's"
check "Elite and its modules are removed again" install_with install-after.sh --remove
fresh_pc
switch before
check "the install command installs everything again, while key A signs" install_with install-before.sh
switch stolen
update_system > "$T/update.log" 2>&1 || :
check "the system update has installed the thief's packages again" took_the_thiefs
check "this PC holds Tray Icons back" hold trayicons on
switch later
echo /wheelguard/ > "$T/away"
check "while Wheelguard's site is away, the install command does not call it done" not_done
check "it has said which three were never Elite's releases, before it changed anything" named "Careful: this PC has a version of"
check "this PC no longer trusts key A anywhere" no knows "$A"
case "$SYSTEM" in      # (On Arch it is pacman that stops, for the whole system: it can't get Wheelguard's list.)
  arch) ;;
  *)    check "it names Wheelguard and Tray Icons as not finished" says "Not finished:.* (trayicons.* wheelguard|wheelguard.* trayicons)" ;;
esac
: > "$T/away"
check "this PC holds the thief's Wheelguard back as well" hold wheelguard on
check "with the site back, it still does not call it done while those two are held back" not_done
check "it names Tray Icons and Wheelguard as not finished" says "Not finished:.* (trayicons.* wheelguard|wheelguard.* trayicons)"
check "and the package that Elite never had" says "Also on this PC, and not a package of Elite.s:.* elite-tools"
held_stay() {   # all but the two held back are the new key's 4.0
  local p bad=0
  for p in elite $MODULES; do
    case "$p" in
      trayicons) [ "$(made "$p")" = "trayicons 1.0 a" ] ;;
      wheelguard) [ "$(made "$p")" = "wheelguard 3.0 a" ] ;;
      *) [ "$(made "$p")" = "$p 4.0 b" ] ;;
    esac || { echo "$p is '$(made "$p")'"; bad=1; }
  done
  return $bad
}
check "the other five are version 4.0, each the package that B signed; the two held back are as they were" held_stay
check "the package that Elite never had is taken off" drop elite-tools
check "the hold on Tray Icons is let go" hold trayicons off
check "run again, it does not call it done: the thief's Wheelguard is still held back" not_done
check "it names Wheelguard, and nothing else, as not finished" eval 'says "Not finished:.* wheelguard" && ! grep -Eq "Not finished:.* trayicons|Also on this PC|Not checked" "$T/said"'
check "it still says which three were never Elite's releases" named "Careful: when this command ran before, it found a version of"
check "Tray Icons is version 4.0 now, the package that B signed; the thief's Wheelguard is still here" \
  eval '[ "$(made trayicons)" = "trayicons 4.0 b" ] && [ "$(made wheelguard)" = "wheelguard 3.0 a" ]'
check "the hold on Wheelguard is let go" hold wheelguard off
check "when a step that installs is refused, it stops and does not call it done" refused "$install_step"
check "the install command ends well" install_with install-after.sh
check "all seven are version 4.0, each the package that B signed" all_made 4.0 b
check "this PC does not trust key A" no knows "$A"
check "it keeps nothing that A signed" no kept_from "$A"
check "run once more, it ends well and warns of nothing" eval 'install_with install-after.sh && quiet'
check "the system update works, without a word about a signature" update_without_a_word
if [ "$SYSTEM" = ubuntu ]; then      # (dnf knows who signed what is installed; on Arch pacman stops when a site is away)
  echo /wheelguard/ > "$T/away"
  check "run while Wheelguard's site is away, it says that Wheelguard could not be checked, and does not call it done" \
    eval 'not_done && says "Not checked:.* wheelguard"'
  : > "$T/away"
  check "with the site back, it ends well and warns of nothing" eval 'install_with install-after.sh && quiet'
fi

echo "== 9. a PC with Clipperino only, moved by hand as the guide says"
check "Elite and its modules are removed again" install_with install-after.sh --remove
fresh_pc
switch before
alone() {   # Clipperino by itself, installed while key A signs
  case "$SYSTEM" in
    fedora) rpm --import "$T/key-a.asc" && dnf install -y https://djshiye.github.io/clipperino/rpm/clipperino-1.0-1.noarch.rpm \
              && dnf makecache -y --refresh && as "dnf makecache -y --refresh" ;;
    ubuntu) curl -fsS -o /tmp/clipperino.deb https://djshiye.github.io/clipperino/apt/clipperino_1.0_all.deb \
              && apt-get install -y /tmp/clipperino.deb && apt-get update ;;
    arch)   pacman-key --add "$T/key-a.asc" && pacman-key --lsign-key "$A" \
              && printf '\n[clipperino]\nSigLevel = Required DatabaseRequired\nServer = https://djshiye.github.io/clipperino/arch\n' >> /etc/pacman.conf \
              && pacman -Sy --noconfirm clipperino ;;
  esac
}
check "Clipperino 1.0 is installed by itself" alone
check "it is there" test "$(installed clipperino || :)" = 1.0
check "this PC trusts key A" knows "$A"
switch thief
update_system > "$T/update.log" 2>&1 || :
check "the system update has installed the thief's Clipperino 3.0" test "$(made clipperino)" = "clipperino 3.0 a"
switch after
guide_block() {   # first | Fedora | Ubuntu | Arch: the commands of that part of the guide
  awk -v want="$1" '
    /^### A PC with a module, but without Elite/ { on = 1; next }
    /^### / { on = 0 }
    !on { next }
    /^```sh$/ { n++; take = (want == "first" ? n == 1 : last == "On " want ":"); next }
    /^```$/ { take = 0; next }
    take { print; next }
    NF { last = $0 }' docs/SIGNING.md
}
case "$SYSTEM" in fedora) part=Fedora ;; ubuntu) part=Ubuntu ;; arch) part=Arch ;; esac
{
  guide_block first | sed -e 's/^m=.*/m=clipperino/' -e "s/^old=.*/old=$A/" -e "s/^new=.*/new=$B/"
  guide_block "$part"
} > "$HOME_DIR/by-hand.sh"
as_written() {   # the guide gives the three values and at least three commands for this system
  grep -qx 'm=clipperino' "$HOME_DIR/by-hand.sh" && grep -qx "old=$A" "$HOME_DIR/by-hand.sh" && grep -qx "new=$B" "$HOME_DIR/by-hand.sh" \
    && [ "$(guide_block "$part" | grep -c sudo)" -ge 3 ] || { cat "$HOME_DIR/by-hand.sh"; return 1; }
}
by_hand() { as "sh -eu by-hand.sh" > "$T/said" 2>&1 || { cat "$T/said"; return 1; }; ! grep -q STOP "$T/said"; }
check "the guide has the commands for this system" as_written
check "the commands of the guide run through" by_hand
check "they show the version that was here, for the person to hold against the release notes" grep -q '3\.0' "$T/said"
check "Clipperino is version 2.0, the package that B signed" test "$(made clipperino)" = "clipperino 2.0 b"
check "this PC trusts key B" knows "$B"
check "this PC no longer trusts key A anywhere" no knows "$A"
check "it keeps nothing that A signed" no kept_from "$A"
check "the system update works, without a word about a signature" update_without_a_word
switch thief
update_system > "$T/update.log" 2>&1 || :
check "the thief's Clipperino 3.0 is not installed" test "$(installed clipperino || :)" = 2.0

switch after
check "on that PC, the install command then installs Elite and the other five modules" install_with install-after.sh
check "it warns of nothing" quiet
check "all seven are version 2.0, each the package that B signed" all_made 2.0 b
check "the system update works, without a word about a signature" update_without_a_word

echo "== 10. honest PCs: nobody else's package was ever on them, and none is spoken of"
check "Elite and its modules are removed again" install_with install-after.sh --remove
fresh_pc
switch before
check "the install command installs everything again, while key A signs" install_with install-before.sh
switch after
one_by_hand() {   # in a hurry, and not as the guide says: Spawn alone is given the new key and updated
  case "$SYSTEM" in
    fedora) install -m644 "$T/key-b.asc" /etc/pki/rpm-gpg/RPM-GPG-KEY-spawn && rpm --import "$T/key-b.asc" \
              && rm -rf /var/cache/libdnf5/spawn-* && dnf upgrade -y --refresh spawn ;;
    ubuntu) install -m644 "$T/key-b.asc" /usr/share/keyrings/spawn.asc && { apt-get update || :; } \
              && apt-get install -y --only-upgrade spawn ;;
    arch)   pacman-key --add "$T/key-b.asc" && pacman-key --lsign-key "$B" && pacman -Sy --noconfirm spawn ;;
  esac > "$T/hand.log" 2>&1
  [ "$(made spawn)" = "spawn 2.0 b" ] && [ "$(made wheelguard)" = "wheelguard 1.0 a" ] || { cat "$T/hand.log"; return 1; }
}
put_back() {   # the old Spawn 1.0, from its package file
  local f
  case "$SYSTEM" in
    fedora) dnf downgrade -y "$T/before/spawn/rpms/spawn-1.0-1.noarch.rpm" ;;
    ubuntu) apt-get install -y --allow-downgrades "$T/before/spawn/apt/spawn_1.0_all.deb" ;;
    arch)   f="$(mktemp -d)" && cp "$T/before/spawn/arch/spawn-1.0-1-any.pkg.tar.xz" "$f/" \
              && pacman -U --noconfirm "$f/spawn-1.0-1-any.pkg.tar.xz" ;;
  esac > "$T/hand.log" 2>&1
  [ "$(made spawn)" = "spawn 1.0 a" ] || { cat "$T/hand.log"; return 1; }
}
nobody_elses() { ! grep -Eq "Careful|Also on this PC" "$T/said" || { cat "$T/said"; return 1; }; }
check "somebody gives Spawn alone the new key by hand and updates it: only Spawn is the new key's 2.0" one_by_hand
check "the install command ends well" install_with install-after.sh
check "it speaks of nobody else's package: that Spawn is the new key's own release" nobody_elses
check "all seven are version 2.0, each the package that B signed" all_made 2.0 b
check "this PC no longer trusts key A anywhere" no knows "$A"
check "later the old Spawn 1.0 is put back from its package file" put_back
check "the install command ends well" install_with install-after.sh
check "it speaks of nobody else's package: the other seven are the new key's own releases" nobody_elses
check "all seven are version 2.0 again, each the package that B signed" all_made 2.0 b
check "this PC no longer trusts key A anywhere" no knows "$A"
check "the system update works, without a word about a signature" update_without_a_word

echo
if [ "$FAILED" = 0 ]; then echo "The key change works on $PRETTY_NAME."; else echo "$FAILED checks failed on $PRETTY_NAME."; fi
exit "$FAILED"
