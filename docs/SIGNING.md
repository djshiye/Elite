# How the packages are signed

The Elite packages in the dnf, apt and pacman repositories, and each repository's own
index, are signed with Dino's own OpenPGP key. The same key signs the repositories of Dino's six
modules (Fedora Glass, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard), each of which
publishes its own package: Elite depends on them, so one key is what your PC trusts for all of it.
(The other four modules come from extensions.gnome.org, with its own checks, not from these
repositories.) The signing happens on Dino's PC. The private key
is never on GitHub, in GitHub Actions, or anywhere online.

```
GitHub Actions           Dino's PC                   GitHub Actions          Your PC
Release workflow    ->   elite-sign             ->   Repository         ->   dnf / apt / pacman
builds the packages      checks where they came      checks every            checks every
(unsigned) as a DRAFT    from, signs them and the    signature, publishes    signature
and signs a provenance   indexes, uploads, then
record                   publishes the release
```

- **Release** (`release.yml`) runs only for a commit that is on `main` (a pushed `v*` tag that
  points anywhere else is refused, and a run from the Actions tab must run on `main`). It builds
  the Fedora RPM, the Ubuntu 26.10 `.deb` and the Arch package (each installed and checked in its own
  clean container first), attaches them to a **draft** GitHub release with their `SHA256SUMS`,
  and records a **build provenance attestation** for each package: a statement, signed through
  GitHub's Sigstore service with a certificate that only this workflow run can get, saying
  "release.yml built this file from commit X". The release is a draft so that nobody can
  install the unsigned packages from the release page: it is public only once they are signed.
  The tag is made by the workflow before the draft, so publishing the draft later starts no
  second workflow run.
- **`elite-sign`** (`packaging/elite-sign`), run on Dino's PC, checks before it
  signs anything that:
  1. the release's tag points at a commit that is on `main`;
  2. every package matches the release's `SHA256SUMS` and has the right name and version;
  3. every package has a build provenance attestation from this repository's `release.yml`,
     for exactly that commit, made on GitHub's own runners (`gh attestation verify`).

  If any check fails it signs nothing, stops with an error, and (when it runs by itself) shows a
  notification that the release was **not** signed and why. Otherwise it signs the new release's
  packages, builds and signs the indexes (`repomd.xml.asc`, apt `InRelease`, the pacman database),
  checks everything the way dnf, apt and pacman will, uploads the result to the release as
  `elite-repo.tar.gz`, **publishes the draft release** (`gh release edit --draft=false`, only now,
  after every check passed) and starts the Repository workflow. If the signer
  stops after the upload and before publishing, the next run finds the draft again and finishes.
- **The two releases before it** stay in the repository, so `dnf downgrade` can go back. They are
  not signed again: their packages are taken from the earlier signed repository, and each one is
  kept only if Dino's signature on it (for Ubuntu: on the index that lists its checksum) still
  verifies. Anything else is left out.
- **Repository** (`repo.yml`) has no key and can't sign. It publishes only if every package
  and index is signed by the key in `packaging/RPM-GPG-KEY-elite` on `main`, real `apt`
  (Ubuntu 26.04 for `apt/`, Ubuntu 26.10 for `apt/gnome51/`) and `pacman` (Arch) accept the
  repositories, and the version is not older than
  the one the site serves.
- **Your PC** checks the index and every package against the key it trusts. It never takes a new
  key from the web by itself.

Signing key: Dino Klisura (djshiye package signing), RSA 4096, fingerprint
`D49A 3081 6825 7FDB F9D5 AE14 BD1A C1C6 F56A 7252` (dnf shows it as
`D49A308168257FDBF9D5AE14BD1AC1C6F56A7252`, without spaces).

## First install

The install commands in [INSTALL.md](INSTALL.md) (and `install.sh`) download the key from the site and
refuse it unless its fingerprint is exactly the one above (and it is the only key in the file).
Only then do they trust it and install `elite`, and with it the six module packages it depends on,
from the signed repositories (Elite's and each module's, all checked against that one key):

- **Fedora**: the key goes to `/etc/pki/rpm-gpg/RPM-GPG-KEY-elite` and into rpm, a
  temporary `elite-setup.repo` (with `gpgcheck=1` and `repo_gpgcheck=1`) installs the
  package, and is removed again; the six module repositories are given to the same `dnf install`
  with `--repofrompath`, with the same `gpgcheck=1`, `repo_gpgcheck=1` and the key, so they are
  never written to disk. From then on the package's own `elite.repo` (and each module package's
  own repository file) is used.
- **Ubuntu**: the key goes to `/usr/share/keyrings/elite.asc` (the same file the package
  ships), a temporary `elite-setup.sources` with `Signed-By` (Elite's repository and the six
  module repositories, all with that one key) installs the packages, and is removed again.
  Each module package brings its own source.
- **Arch**: the key goes to a private temporary file and is added with `pacman-key --add` only
  after its fingerprint is checked; `pacman-key --lsign-key` then trusts only the key with that
  fingerprint. The `[elite]` block and a block for each module repository (all
  `SigLevel = Required DatabaseRequired`) go into `/etc/pacman.conf`, because a pacman package cannot
  add a repository by itself.

If dnf asks `Is this ok [y/N]` about the key, check that it shows the fingerprint above, then
answer `y`.

## What this protects, and what it does not

Protected:

- **Someone who can change the GitHub releases** (upload or replace files, or edit `SHA256SUMS`)
  can't get a package signed: their files have no attestation from `release.yml`.
- **A `v*` tag pushed for a commit that is not on `main`** (for example from a side branch) is
  refused twice: the Release workflow stops, and `elite-sign` refuses it.
- **Someone who can change the website** (GitHub Pages) can't change a package or the key your PC
  trusts: every package and index must be signed by the key, which your PC already has. The first
  install refuses any key with another fingerprint.
- **The private key** never leaves Dino's PC.

Not protected:

- **Code that reaches `main`.** The checks prove that a package was built by the Release workflow
  from a commit on `main`, not that the commit is good. Anyone who can push or merge to `main` (or
  who gets into Dino's GitHub account) can release, and Dino's PC will sign it. Branch protection
  on `main` and reviewing what is merged are what guard that.
- **Dino's PC.** Whoever controls it can sign anything with the key.
- **Holding updates back.** Someone who controls the website can stop serving new versions, or keep
  serving the current signed one. They can't serve an unsigned or changed package.
- **The fingerprint you check.** It is printed here, in INSTALL.md and in `install.sh`. If both were changed on
  GitHub, a new install that follows them would trust the wrong key; PCs that already have Elite would not.

## One-time setup (Dino's PC)

Elite uses the same key as Fedora Glass and Tray Icons, so nothing new is made. On the PC that
already signs Fedora Glass:

```sh
sudo dnf install rpm-sign createrepo_c gh
gh auth status || gh auth login
mkdir -p ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/djshiye/Elite/main/packaging/elite-sign -o ~/.local/bin/elite-sign
chmod +x ~/.local/bin/elite-sign
elite-sign setup
```

`setup` picks your signing key (if you have several it lists them: run it again with the one you
want), checks that it can sign, and saves the public key to
`~/.config/elite-signing/RPM-GPG-KEY-elite`. It must be the same key as
`packaging/RPM-GPG-KEY-elite` on `main` (the signer refuses to sign otherwise).

## The signer updates itself

The signer on your PC is a copy of `packaging/elite-sign`. Since 2026-12-21 it keeps itself up to
date: each time the timer runs it, it first fetches `packaging/elite-sign` from `main` and, when that
differs, checks that it is a whole bash script of this signer for `djshiye/Elite` (`bash -n`, the
repository name, the `auto` command) and swaps itself for it, then carries on as the new version.
You get a notification when that happens. A copy that fails any check is ignored and the old one
keeps working.

This trusts nothing new: every package the timer signs is built from `main` already, so whoever
could change the signer on `main` could already ship a package that your PC installs.

A signer older than this (before 2026-12-21) can't update itself. Replace it once, the last time
by hand:

```sh
curl -fsSL https://raw.githubusercontent.com/djshiye/Elite/main/packaging/elite-sign -o ~/.local/bin/elite-sign.new &&
bash -n ~/.local/bin/elite-sign.new && chmod +x ~/.local/bin/elite-sign.new &&
mv ~/.local/bin/elite-sign.new ~/.local/bin/elite-sign
```

## Turn on the website (once, in GitHub's settings)

The repository is served from GitHub Pages at <https://djshiye.github.io/Elite>. Before the first
signed release: open the repository's **Settings → Pages**, and under **Build and deployment**
set **Source** to **GitHub Actions**. Nothing is on the site until the first release is signed.

## Protect the v* tags (once, in GitHub's settings)

So nobody can move or delete a release tag after the fact:

1. On GitHub open the repository's **Settings → Rules → Rulesets → New ruleset → New tag
   ruleset**.
2. Name it `Release tags`, set **Enforcement status** to **Active**.
3. Under **Target tags** choose **Add target → Include by pattern** and enter `v*`.
4. Tick **Restrict updates**, **Restrict deletions** and **Block force pushes**, then **Create**.

Leave **Restrict creations** off: releases started from the Actions tab create their tag from the
workflow, and that rule would stop them. (Tags for commits that are not on `main` are refused
anyway, see above.)

## Back up the key (once, and keep it offline)

If you already made a backup with `fedora-glass-sign backup`, it is the same key: you are done.
Otherwise:

```sh
elite-sign backup /run/media/$USER/<your USB stick>
```

This writes `elite-signing-key-backup.asc`: your private key, encrypted with a new password
that you choose (store that password in your password manager), plus the key's revocation
certificate if gpg made one. Keep the stick somewhere safe. Never put the backup in this repository,
in GitHub, or in a cloud-synced folder.

To restore it on a reset or new PC:

```sh
gpg -d /run/media/$USER/<your USB stick>/elite-signing-key-backup.asc | gpg --import
elite-sign setup
```

## Each release: automatic

Turn it on once:

```sh
elite-sign enable-auto
```

If gpg opens a password window, tick **Save in password manager**, so GNOME's keyring can unlock the
key from then on. This adds a small systemd user timer (`elite-sign.timer`) that looks for a
new release every 10 minutes while you are logged in. When one appears, it checks and signs it as
above and shows **"signed, publishing it now"**. A later run shows **"published"** once the website
really serves the new version.

If the website stays behind (the publish workflow sometimes times out), the timer starts the
publish workflow again, at most 3 times and at least 20 minutes apart, and says so each time. After
that it stops and shows **"signed but NOT published"**, with a link to the workflow runs.

A new release is a draft until then (only you can see it on the releases page); it goes public
at the moment you get **"signed, publishing it now"**.

If a release fails a check, it shows **"was NOT signed"** and why. If something else goes wrong (for
example the password window was closed) it shows why. Either way it tries again an hour later. The
details of the last run are in `~/.config/elite-signing/auto.log`.

The key still never leaves your PC. If your PC is off when a release comes out, it is signed a few
minutes after you next log in.

To turn it off: `elite-sign disable-auto`. To sign a release by hand:
`elite-sign` (latest) or `elite-sign vX.Y.Z`.

## Lost key

If the key is gone and there is no backup, PCs with Elite keep working: they only refuse new
updates, because nothing new is signed by the key they trust. To move on to a new key:

1. Make a new key (`gpg --quick-gen-key "Your Name <you@example.com>" default default never`) and
   run `elite-sign setup` and `elite-sign backup ...` with it.
2. Replace `packaging/RPM-GPG-KEY-elite` on `main` with the new public key, put the new
   fingerprint in the install steps in INSTALL.md and `install.sh` and in this file, release a new version, and run
   `elite-sign` for it. Packages of older releases are signed by the old key, so the new
   repository holds only the new release.
3. On each PC, once, run `install.sh` again (they check the new
   fingerprint and trust the new key), then `sudo dnf upgrade --refresh` (Ubuntu:
   `sudo apt update && sudo apt upgrade`, Arch: `sudo pacman -Syu`).

This step is by hand on purpose: if a PC took a new key from the website by itself, anyone who got
into the GitHub account could swap the key and ship their own packages.
