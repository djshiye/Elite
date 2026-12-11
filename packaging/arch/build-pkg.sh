#!/bin/sh
# Builds the Arch package: packaging/arch/build-pkg.sh OUT_DIR [SHELL_MAJOR]
# Run from the source folder, as a normal user with base-devel (makepkg refuses root).
set -eu
out="$(realpath -m "$1")"
ver="$(sh packaging/version.sh)"
shell_major="${2:-$(sh packaging/shell-major.sh)}"
case "$shell_major" in ''|*[!0-9]*) echo "bad GNOME Shell major: $shell_major" >&2; exit 1 ;; esac
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
if [ -n "${ELITE_TARBALL:-}" ]; then
    cp "$ELITE_TARBALL" "$work/elite-$ver.tar.gz"
else
    git archive --format=tar.gz --prefix="elite-$ver/" -o "$work/elite-$ver.tar.gz" HEAD
fi
sum="$(sha256sum "$work/elite-$ver.tar.gz" | cut -d' ' -f1)"
sed -e "s/@VERSION@/$ver/" -e "s/@SHA256@/$sum/" -e "s/@SHELL@/$shell_major/g" \
    packaging/arch/PKGBUILD > "$work/PKGBUILD"
cp packaging/arch/elite.install "$work/"
mkdir -p "$out"
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct 2>/dev/null || date +%s)}"
(cd "$work" && PKGEXT=.pkg.tar.xz PKGDEST="$out" \
    PACKAGER="Dino Klisura <115914552+djshiye@users.noreply.github.com>" \
    makepkg --nodeps --noconfirm --clean --cleanbuild >/dev/null)
ls "$out"/elite-"$ver"-1-"$(uname -m)".pkg.tar.xz
