#!/bin/sh
# CI only. Builds a stand-in package for each of Dino's six modules, so the Elite package can be
# installed and probed in a clean container before the real module packages are published with
# the layout Elite 0.2.0 depends on. The real-GNOME test swaps them for the real packages
# (packaging/ci-real-modules.sh).
#
#   sh packaging/ci-module-stubs.sh rpm|deb|arch OUT_DIR
#
# Each stand-in has the module's package name (the one Elite depends on) and carries only what
# Elite's own checks need from that module: its settings schema, copied from vendor/ (the same
# file the real package installs into /usr/share/glib-2.0/schemas), so that the distro's schema
# trigger compiles Elite's defaults override against it exactly as it does in a real transaction.
# They hold no extension, program or hook. They never leave CI: nothing publishes them.
set -eu
kind="${1:-}"
out="$(realpath -m "${2:-}")"
case "$kind" in rpm|deb|arch) ;; *) echo "usage: $0 rpm|deb|arch OUT_DIR" >&2; exit 2 ;; esac
[ -d modules ] && [ -d vendor ] || { echo "run from the Elite source tree" >&2; exit 1; }
mkdir -p "$out"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# The modules whose manifest says "origin": "own" (the packages Elite depends on).
own_modules() {
    python3 -I -c 'import glob,json,os
for p in sorted(glob.glob("modules/*/module.json")):
    if json.load(open(p)).get("origin") == "own":
        print(os.path.basename(os.path.dirname(p)))'
}

for id in $(own_modules); do
    root="$work/$id"
    install -d "$root/usr/share/glib-2.0/schemas" "$root/usr/share/elite-ci"
    printf 'stand-in for the %s package (CI only)\n' "$id" > "$root/usr/share/elite-ci/$id"
    find "vendor/$id" -name '*.gschema.xml' ! -path '*/cargo-vendor/*' ! -path '*/migration/*' \
        -exec install -m644 -t "$root/usr/share/glib-2.0/schemas" {} +
    rmdir "$root/usr/share/glib-2.0/schemas" 2>/dev/null || :
    chmod -R go-w "$root"
    desc="Stand-in for the $id package, for Elite's CI only"
    case "$kind" in
        rpm)
            {
                printf 'Name: %s\nVersion: 0\nRelease: 0.ci\nSummary: %s\nLicense: Apache-2.0\nBuildArch: noarch\n' "$id" "$desc"
                printf '%%description\n%s\n%%install\ncp -a %s/. %%{buildroot}/\n%%files\n' "$desc" "$root"
                (cd "$root" && find . -type f | sed -e 's|^\.||')
            } > "$work/$id.spec"
            rpmbuild -bb --define "_topdir $work/rpm" "$work/$id.spec" >"$work/rpmbuild.log" 2>&1 \
                || { cat "$work/rpmbuild.log"; exit 1; }
            cp "$work"/rpm/RPMS/noarch/"$id"-*.rpm "$out/" ;;
        deb)
            install -d "$root/DEBIAN"
            printf 'Package: %s\nVersion: 0~ci\nArchitecture: all\nMaintainer: CI <ci@invalid>\nSection: misc\nPriority: optional\nDescription: %s\n' \
                "$id" "$desc" > "$root/DEBIAN/control"
            dpkg-deb --root-owner-group -Zxz --build "$root" "$out/${id}_0~ci_all.deb" >/dev/null ;;
        arch)
            printf 'pkgname = %s\npkgbase = %s\npkgver = 0-1\npkgdesc = %s\nurl = https://github.com/djshiye/Elite\nbuilddate = 0\npackager = CI\nsize = 1024\narch = any\nlicense = Apache-2.0\n' \
                "$id" "$id" "$desc" > "$root/.PKGINFO"
            (cd "$root" && tar --owner=0 --group=0 -cJf "$out/$id-0-1-any.pkg.tar.xz" .PKGINFO usr) ;;
    esac
done
ls "$out"
