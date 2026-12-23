# Third-party extensions in Elite

Elite sets up four extensions it doesn't write: Dash to Panel, Just
Perfection, Extension List and Deja Window. People get them from
extensions.gnome.org, unchanged and in whatever version is there: `elite setup`
asks GNOME Shell to install each at the first login, and GNOME updates them.

This repository also keeps a copy of each, for Elite's checks and tests only.
The copies are never shipped and can be older than what people have. This page
is about those copies. Credits and licenses are in `THIRD_PARTY_NOTICES.md`.

## Where things live

| Path | What |
|---|---|
| `vendor/<id>/` | Upstream source, byte-for-byte, minus the excluded files listed in the notices. Extension List has one folder per GNOME major: `vendor/extension-list/50/`, `.../51/`. |
| `modules/<id>/module.json` | Name, license, authors, GNOME versions, UUID, schema id, and the pin: repo, tag, full commit id, `tree_sha256` of the vendored files, and `license_sha256`. |
| `modules/<id>/recipe.py` | How to turn the source into an installable extension, mirroring each upstream's own build. |
| `tools/vendor.py` | The one tool for pinning, verifying, updating and building every module. |
| `tests/smoke/headless-shell.sh` | Loads the installed extensions in a real headless GNOME Shell and reports their state. |

## Everyday commands

```sh
python3 tools/vendor.py list                 # what is pinned where
python3 tools/vendor.py verify               # offline: vendored files match the pins
python3 tools/vendor.py check-updates        # online: newer upstream releases?
python3 tools/vendor.py audit                # online: re-download each pinned commit, prove the copy is identical
python3 tools/vendor.py build all --shell 51 --out build/   # installable <uuid>/ trees
```

## Refreshing a copy

```sh
python3 tools/vendor.py sync dash-to-panel                 # newest release
python3 tools/vendor.py sync dash-to-panel --to v75        # a specific tag
python3 tools/vendor.py sync extension-list --shell 52     # new GNOME version: adds a variant
python3 tools/vendor.py sync all-updates                   # everything with a newer upstream
```

`sync` fetches only that one commit over https from an allowlisted host
(github.com, gitlab.gnome.org, gitlab.com), checks the commit id matches what
the tag points to, refuses symlinks, copies the files, and rewrites the pin.
If the upstream license file changed, it stops and asks a person to review
it (`--accept-license-change` after review). Then: build, run the smoke test
for GNOME 51, and review `git diff --stat vendor/` in the pull request.

How each one tracks upstream:

| Module | Tracks | Notes |
|---|---|---|
| dash-to-panel | tags `vN` | One release covers GNOME 46-51. |
| just-perfection | tags `N.0` on gitlab.gnome.org | One release covers GNOME 45-51. |
| extension-list | tags `<major>.N`, one variant per GNOME major | Upstream supports only one GNOME version per release, so there is one copy per major. |
| deja-window | branch `main` | Upstream has no tags; pinned to a reviewed commit. |

## Build tools

`glib-compile-schemas`, `glib-compile-resources` and `msgfmt` for all four;
`meson` >= 1.10, `ninja` and `sassc` for Extension List.

## Tested

With the copies, on 2026-12-10 (before Elite 0.2.0 stopped shipping them): built with `tools/vendor.py` and installed system-wide (schemas
in the system folder, none inside the extension folders), all four enabled
together: every extension reached the ACTIVE state with no extension errors,
and each one's settings window opened, on GNOME Shell 50.1 (Ubuntu 26.04) and
51.0 (Ubuntu 27.04 development). One run in three on GNOME 51 logged a
harmless error from GNOME's own `dash.js` (`firstIcon.icon is null`) while a
settings window opened; it did not repeat with any subset of the extensions.
