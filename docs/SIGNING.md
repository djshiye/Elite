# How the packages are signed

The Elite packages in the dnf, apt and pacman repositories, and each repository's own
index, are signed with Dino's own OpenPGP key. The same key signs the repositories of Dino's six
modules (Everglass, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard), each of which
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
  who gets into Dino's GitHub account) can release, and Dino's PC will sign it. A release also
  brings the signer that Dino's PC runs from then on (see "The signer updates itself"). The pull
  request rule on `main` and reviewing what is merged are what guard that.
- **Dino's PC.** Whoever controls it can sign anything with the key.
- **Holding updates back.** Someone who controls the website can stop serving new versions, or keep
  serving the current signed one. They can't serve an unsigned or changed package.
- **The fingerprint you check.** It is printed here, in INSTALL.md and in `install.sh`. If both were changed on
  GitHub, a new install that follows them would trust the wrong key; PCs that already have Elite would not.

## One-time setup (Dino's PC)

Elite uses the same key as Everglass and Tray Icons, so nothing new is made. On the PC that
already signs Everglass:

```sh
sudo dnf install rpm-sign createrepo_c gh
gh auth status || gh auth login
mkdir -p ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/djshiye/Elite/main/packaging/elite-sign -o ~/.local/bin/elite-sign
chmod +x ~/.local/bin/elite-sign
rm -f ~/.config/elite-signing/signer-release   # a copy from main: see "The signer updates itself"
elite-sign setup
```

`setup` picks your signing key (if you have several it lists them: run it again with the one you
want), checks that it can sign, and saves the public key to
`~/.config/elite-signing/RPM-GPG-KEY-elite`. It must be the same key as
`packaging/RPM-GPG-KEY-elite` on `main` (the signer refuses to sign otherwise).

## The signer updates itself

The signer on your PC is a copy of `packaging/elite-sign`. It keeps itself up to date, so a change
to it never needs your hands. It takes a new copy of itself from one place only: **a release**.

Each time the timer runs, it looks at the newest release. If that release is newer than the one its
own copy came with, it:

1. checks the release: the tag points at a commit on `main`; every file in the release's
   `SHA256SUMS` matches its checksum and has a build provenance attestation from `release.yml`
   for exactly that commit; and every RPM in it is of the tag's version (so files that were
   really built for an older release can't pass under a new tag);
2. takes `packaging/elite-sign` from exactly that commit;
3. checks that it is a whole signer for `djshiye/Elite`, and lets the new copy show on your PC
   that it starts (its tools are installed, it finds your key) and that it can do this same
   update itself. For that the new copy makes a trial run: a copy of it, noted as the signer of
   an older release and with its notes in a folder of its own, has to take the signer from this
   very release and end up as the same file. While it is on trial it can sign nothing;
4. keeps the copy it replaces as `~/.config/elite-signing/signer-before`, swaps itself for the new
   one and carries on as the new copy, which then signs that release.

You get a notification when that happens, with a link to what changed in the signer.

A release is signed only by the signer that came with it, or a newer one. If a step above fails,
nothing is swapped, and that release is not signed for now: you get **"could not be signed yet"**
or **"was NOT signed"** with the reason, the signer you have stays as it is, and it tries again an
hour later. The reason is also in `~/.config/elite-signing/self-update.log`. (For a release that
is signed and public already, the notification is **"the signer could not update itself"**, once.)

What this gives you:

- **A change that is only on `main` does nothing on your PC.** Until 2026-12-23 the signer took its
  newest copy straight from `main` every ten minutes, so a change ran on your PC, next to the key,
  within minutes of a merge and before any test had finished. Now it arrives with the next release,
  after the Release workflow ran the tests and built the packages from that commit.
- **No going back.** The signer of an older release is never taken, also not when a newer release
  is deleted, and not when someone puts a higher tag on an older release's commit and files.
- **A new copy that could not take the next one is never taken.** It has to do this very update
  in a trial run first, so one bad release can't leave your PC with a signer that is stuck.
- **Nothing waits for ever.** A call to GitHub that hangs is cut off after 30 minutes and a new
  copy's trial after 25, so a run can't keep the lock and stop the runs after it.
- **A way back for you.** `install -m 755 ~/.config/elite-signing/signer-before ~/.local/bin/elite-sign`
  puts the previous copy back. It stays until the next release.

What it does not give you: someone who can put commits on `main` and start a release still decides
what the signer is, just as they decide what is in the packages (see "Not protected" above). A
signer is worth more to them than one package, because it runs as you, on your PC, next to the key.
That is what the pull request rule on `main` is for.

A release never changes once it is out, and the signer looks at each release once. So a fix to the
signer needs a new version: building the same version again brings the same commit, and with it
the same signer.

The first time a copy runs on a PC (`~/.config/elite-signing/signer-release` does not exist yet)
it takes nothing: it checks the newest release as above and notes it. You installed that copy from
`main`, which is at least as new as the newest release, so only a later release can bring a newer
signer.

For whoever changes the Release workflow or the signer: the copies on PCs follow a new release
only while these stay as they are. A change to any of them has to come in two releases: first a
signer that knows the new way, then the change itself. Otherwise the signers on PCs can't follow,
and have to be replaced by hand.

- The signer's path, `packaging/elite-sign`, and release tags of the form `v1.2.3`.
- The release has `SHA256SUMS`, and every file named in it has an attestation from
  `.github/workflows/release.yml` (under that name) for the tag's commit.
- The release has an RPM whose version is the tag's.
- `elite-sign self-check TAG` prints `signer ready` as its last line.
- The new signer needs no tool that is not on the PC yet.

Signers from 2026-12-21 to 2026-12-23 (they take their newest copy from `main`) move to this one
by themselves, the last time from `main`, and note the newest release in the same run. One thing
to mind on that day: merge this change while no release is being built or waiting to be signed. A
release built before the change brings the old signer, which the new one can't try out, so it
would not be signed, and that version would have to be released again under the next number.

A signer older than 2026-12-21 can't update itself. Replace it once, the last time by hand:

```sh
curl -fsSL https://raw.githubusercontent.com/djshiye/Elite/main/packaging/elite-sign -o ~/.local/bin/elite-sign.new &&
bash -n ~/.local/bin/elite-sign.new && chmod +x ~/.local/bin/elite-sign.new &&
mv ~/.local/bin/elite-sign.new ~/.local/bin/elite-sign && rm -f ~/.config/elite-signing/signer-release
```

(The last part makes the next run count as this copy's first, so the copy from `main` is not
swapped for the newest release's.)

## Turn on the website (once, in GitHub's settings)

The repository is served from GitHub Pages at <https://djshiye.github.io/Elite>. Before the first
signed release: open the repository's **Settings → Pages**, and under **Build and deployment**
set **Source** to **GitHub Actions**. Nothing is on the site until the first release is signed.

## Protect main and the v* tags (once, in GitHub's settings)

Your PC signs what the Release workflow builds from `main`, at the commit a `v*` tag names. So in each
of the seven repositories (Elite and the six modules):

- **`main` takes changes through pull requests only.** Nobody can push to it directly, force-push it
  or delete it, the owner included. A pull request needs no approval from a second person: there is
  none. What it gives is one place where every change is listed with its checks before it is merged.
- **A `v*` tag can't be moved or deleted** after the fact.
- **Private vulnerability reporting** is on, so a security problem can be told to Dino alone first.
- **Secret scanning with push protection** is on, so a token pushed by mistake is caught.

`tools/safety-settings.py` shows whether all four are on in all seven, and turns on what is missing
(it only adds, and uses the `gh` login of the PC it runs on):

```sh
python3 tools/safety-settings.py            # only looks
python3 tools/safety-settings.py --apply    # turns on what is missing
```

By hand, the tag rule is: **Settings → Rules → Rulesets → New ruleset → New tag ruleset**, name
`Release tags`, **Enforcement status** Active, **Target tags** `v*`, and tick **Restrict updates**,
**Restrict deletions** and **Block force pushes**. The rule for `main` is a branch ruleset on the
default branch with **Restrict deletions**, **Block force pushes** and **Require a pull request
before merging** (0 approvals).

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

## Stolen or lost key

One key signs Elite and its six modules (Everglass, Tray Icons, SoundMix, Clipperino, Spawn and
Wheelguard), so this plan is for all seven repositories at once. It is rehearsed:
`tests/smoke/keychange/run.sh` plays it through on Fedora, Ubuntu and Arch with two throwaway keys,
stand-in packages and a stand-in website, each time `install.sh` or this guide changes (the **Key
change** checks).

**Lost** means the key is gone and no backup can be read. Nobody can sign, so nothing bad can be
signed either. PCs keep working; they get no updates until they move to a new key. There is no hurry.

**Stolen** means somebody else may hold the private key, for example because Dino's PC was broken
into. They can sign a package that every PC with Elite would take. To get it onto a PC they must also
put it on the website, which takes Dino's GitHub account, or stand between the PC and GitHub. A PC
that was broken into usually gives away its GitHub login too, so treat both as stolen, and start
with step 1 the same day.

### What Dino does

1. **Stolen only: lock GitHub first, from a PC you trust.** Whoever was on your PC may have left
   themselves a way back in, so go through all of it, in your account's **Settings**:
   - **Password and authentication:** a new password, a look at the two-factor methods and passkeys
     (remove any you don't know), and new recovery codes.
   - **Sessions:** sign out every session.
   - **SSH and GPG keys:** delete every key, then add back only those of PCs you trust.
   - **Developer settings → Personal access tokens:** delete them all, both kinds.
   - **Applications:** revoke GitHub CLI and everything you don't know, on all three tabs.
   - **Security log:** what was done with your account, and when.

   In each of the seven repositories, under its **Settings**: **Collaborators**, **Deploy keys**,
   **Webhooks** and **Secrets and variables → Actions** should hold only what you put there. Then
   look through each repository for what you did not do: releases, tags, merged pull requests,
   changes under `.github/workflows`, and runs of the **Repository** workflow (it is what publishes
   the website). Write two things down for each of the seven, because steps 3 and 5 need them:
   - **the last version you released yourself**, and
   - **anything on its website that is not yours**: which version, and from when to when it was
     there. Your new releases need higher numbers than anything a thief put there.

   If the PC that was broken into still runs, turn its seven signers off (`elite-sign disable-auto`,
   and the same for `fedora-glass-sign`, `trayicons-sign`, `soundmix-sign`, `clipperino-sign`,
   `spawn-sign` and `wheelguard-sign`), and do not use that PC for what follows until it is set up
   afresh.
2. **Make the new key** on a PC you trust, and back it up before anything else, into a folder of its
   own. `backup` writes two files with fixed names, so the new key's backup must not go into the
   folder that holds the old one:

   ```sh
   gpg --quick-gen-key "Your Name <you@example.com>" rsa4096 sign never
   elite-sign setup <new fingerprint>
   mkdir /run/media/$USER/<your USB stick>/new-key
   elite-sign backup /run/media/$USER/<your USB stick>/new-key
   ```

   Run `setup <new fingerprint>` for the other six signers as well: each keeps the key it signs
   with in its own folder.

   Then revoke the old key, so that it can never sign again by accident. This takes the **old**
   backup's `elite-signing-key-revoke.rev`. It works without the old private key, but gpg has to
   know the old public key: on a PC that never had it, take it from Elite's repository as it is
   before step 3 (`gpg --import packaging/RPM-GPG-KEY-elite`). Open the `.rev` file in a text editor
   first: its first lines name the key it is for, which must be the old fingerprint, and GnuPG has
   put a colon in front of the line `-----BEGIN PGP PUBLIC KEY BLOCK-----` so that nobody uses the
   file by mistake. Take the colon out, save, and then:
   `gpg --import <folder of the old backup>/elite-signing-key-revoke.rev`
3. **One pull request in each of the seven repositories**, with:
   - the new public key as `packaging/RPM-GPG-KEY-<name>` (after `setup` it is in
     `~/.config/<name>-signing/`). Every package carries this file, which is why each of the seven
     needs a new release;
   - the new fingerprint wherever the old one is printed: the README, the install steps, this guide,
     the website page and a few tests. `git grep -il -e <old fingerprint> -e '<its first four groups, with spaces>'`
     finds them;
   - the next version number, higher than anything that repository's website offers now;
   - in Elite, the three lines at the top of `install.sh`. The new fingerprint goes into `FPR`. The
     old one is added to `RETIRED`: that is what makes a PC forget the old key, so it stays for
     good. And `LAST` gets the last version that you released yourself under the old key, for each
     of the seven, from your notes of step 1: `LAST="elite=0.5.0 fedora-glass=2.0.0 …"`
     (`fedora-glass` stands for `everglass` too). It is how a
     PC finds out that it took a package from somebody else. Take care with these seven numbers: one
     that is too low tells every PC with your own last release that it was broken into, and one that
     is too high lets a thief's package pass.
4. **Release the six modules, and Elite right after.** Have all seven pull requests ready before
   you merge the first. The six module pull requests can be green. Elite's can't be, yet, and that
   is expected this one time: a check that installs from a website with the new key can't pass
   before that website's release is signed.
   - Elite's **Packages** checks and its Install check **source** install the six modules from
     their websites. Run them again once the six module releases are signed: they must be green
     before you merge Elite's pull request.
   - Elite's Install checks **tree**, **old** and **had** also download the key from Elite's
     website, which is the old key until Elite's own release is signed. They stay red on the pull
     request. After the release, the Install check **live** must be green: it is the same test
     against the website.
   - Everything else must be green as always, the **Key change** checks above all.

   The signers sign as usual (each refuses unless the public key on `main` is the key it signs
   with). From the first module's release until Elite's is out, things are broken for everybody, so
   keep that time short; with all seven ready, count on about an hour (an estimate: this has never
   been done for real):
   - A first install fails on every system: first because a module is signed by a key the install
     command doesn't know yet, and, once Elite's pull request is merged, with "the downloaded key is
     not Elite's signing key" until Elite's release is signed.
   - PCs that have Elite get no module updates on Fedora and Ubuntu, and on Arch every
     `pacman -Syu` stops (see "Until a PC has done that"). The install command can't help them
     before Elite's release is out.
   - Somebody who runs the new install command while one module is still signed by the old key: on
     Ubuntu and Arch the package tool stops with a message about that repository. On Fedora the
     command moves the rest and ends in red with "Not finished", naming that module. On none of the
     three does it say "Elite is installed", and running it again later finishes the move.

   Two more things are different this one time. Older releases were signed by the old key and are
   left out of the repositories, so "undo an update" has nothing to go back to until the release
   after. And Elite's last packages for GNOME 50 (Ubuntu 26.04, the `apt/` folder of the website)
   end here: they can't be signed again, and a PC with GNOME 50 can't run the install command.
5. **Tell people**, in Elite's release notes and at the top of the README: run the install command
   once more. Say that on Arch every `pacman -Syu` stops until they have, and that on Ubuntu 26.04
   Elite gets nothing more (`sh install.sh --remove` takes it away cleanly). **Stolen only:** say
   what you found in step 1 as well: which versions on which website were not yours, and from when
   to when. Somebody whose PC updated in that time has to read "A PC that took a package from the
   old key", whatever the install command says on that PC.

### What everybody with Elite does

The install command again, once:

```sh
curl -fsSLO https://raw.githubusercontent.com/djshiye/Elite/main/install.sh
sh install.sh
```

It trusts the new key only if its fingerprint is the one in the script. Then it replaces the copy of
the key that each of the seven packages brought, forgets each retired key everywhere the package
tools keep one, throws away what the old key signed, and brings all seven up to the releases the new
key signed. It ends with "Elite's signing key was replaced. This PC now trusts the new key only" and
"Elite is installed". Running it again is safe.

It takes nothing on trust. It asks for your password first, and if a step is refused or fails it
stops and says so, without calling the move done. Before it installs anything, and again at the
end, it looks whether the old key is really gone from each place in the table below. And at the end
it holds each of the seven against its repository once more. A run that leaves something behind
ends in red, with status 1 and without "Elite is installed":

- **"Not finished"** names a package that is not yet the one the new key signed: its repository has
  no release of the new key yet, or the PC holds that package back (`apt-mark hold`, dnf's
  `versionlock`, pacman's `IgnorePkg`). Run the command again later, or after letting go of the hold.
- **"Not checked"** names a package that could not be held against its repository: the repository
  gave no list, or the step that fetches the package again did not go through. Run the command again.
- **"Also on this PC, and not a package of Elite's"** names a package that has to come off first.
  See "A PC that took a package from the old key".

| | Where the old key is taken from | What it signed, and goes too |
| --- | --- | --- |
| Fedora | the key files in `/etc/pki/rpm-gpg`: `RPM-GPG-KEY-elite`, `RPM-GPG-KEY-fedora-glass`, `RPM-GPG-KEY-trayicons`, `RPM-GPG-KEY-soundmix`, `RPM-GPG-KEY-spawn`, `RPM-GPG-KEY-wheelguard` and `RPM-GPG-KEY-djshiye-clipperino`; rpm's own list (`rpmkeys --delete`); dnf's own copies, in three places: `/var/cache/libdnf5`, the Software app's `/var/cache/PackageKit/<Fedora version>/metadata`, and your `~/.cache/libdnf5` | dnf's package lists of these repositories, in the same three places |
| Ubuntu | the key files `/usr/share/keyrings/<name>.asc` | apt's package lists, `/var/lib/apt/lists/djshiye.github.io_*` |
| Arch | pacman's keyring (`pacman-key --delete`) | `/var/lib/pacman/sync/<name>.db`, Elite's copies in `/var/lib/elite/arch`, and the downloaded packages in `/var/cache/pacman/pkg` |

### Until a PC has done that

- **Fedora and Ubuntu:** Elite and the modules get no more updates. The rest of the system updates
  as before; dnf prints one line for each repository (`repomd.xml GPG signature verification error`)
  and apt a warning.
- **Arch:** every `pacman -Syu` stops, for the whole system, with `invalid or corrupted database
  (PGP signature)`, until the install command has run.
- A PC takes nothing the new key signed before it knows that key. A PC that has moved takes nothing
  the old key signs, also when a thief still holds a module's website and the PC had already seen
  their "update" there (part 6 of the rehearsal).

### A PC that took a package from the old key

A thief who also got onto a website could have offered a package of their own, signed by the old
key, and a PC that still trusted that key would have installed it with its next update. Such a
package ran on that PC with full rights. Putting the right package back does not undo what it may
have done. So if your PC updated while a website offered something that was not Dino's (the
release notes say which versions, and when), treat the PC as broken into: from another PC, change
the passwords you used on it and sign it out of your accounts, copy your own files off it, and set
the system up afresh.

The install command looks for the plain signs of this before it changes anything (parts 7 and 8 of
the rehearsal). It says what it found at once and again in its last lines, and it writes it down in
`/var/lib/elite/key-change` until a run has ended well. So a run that stopped half way, and the run
after it, still say it:

- **"Careful: a version of … was on this PC that was never one of Elite's releases"** names a
  package whose version is above the last one Dino released under the old key (`LAST` in the
  script), or above anything its repository offers. Only rpm keeps each package's signature, so
  which packages are looked at differs: on Fedora those that the old key signed; on Ubuntu those
  whose own copy of the key (`/usr/share/keyrings/<name>.asc`, each package brings one) is not the
  new key; on Arch all seven, on a PC that trusted the old key and not yet the new one when the
  command began. The command puts the repository's own package in its place. Until it has, for
  example because the PC holds that package back, every run names it under "Not finished".
- **"Also on this PC, and not a package of Elite's"** names a package that came the same way and
  that Elite does not have at all. On Fedora that is every other package the old key signed. On
  Ubuntu it is a package named `elite-…` in a version that no other repository offers, and on Arch a
  package that only these repositories list, both on a PC that still trusted the old key when the
  command began. The command prints the line that takes it off, and does not say "Elite is
  installed" while it is there. (A package of your own that it names on Ubuntu: take it off for
  that one run, and put it back afterwards.)

Finding nothing is no proof that nothing happened. A package that carried the number of one of
Dino's own releases looks like that release. On Arch, a PC that was given the new key by hand before
the command ran is not looked at for versions, and a package that is not Elite's is found only while
the PC's lists of these repositories still name it. And a package that ran with full rights could
have covered its tracks: on Ubuntu it only had to bring a copy of the new key. The release notes are
what to go by.

### A PC with a module, but without Elite

Somebody who installed only one module moves that PC by hand. The key is the same for all seven, so
it comes from Elite's site. The fingerprints are printed in Elite's README. The first block checks
that the download is the new key and nothing else, and only then makes the file that the commands
after it use: if it prints STOP, stop.

```sh
m=spawn            # your module: fedora-glass, trayicons, soundmix, clipperino, spawn or wheelguard
old=<fingerprint of the key before>
new=<fingerprint of the new key>
d=$(mktemp -d)
curl -fsSL -o $d/downloaded https://djshiye.github.io/Elite/RPM-GPG-KEY-elite
is=$(gpg --show-keys --with-colons $d/downloaded | awk -F: '$1 == "pub" { n++ } $1 == "fpr" && !f { f = $10 } END { print n ":" f }')
[ "$is" = "1:$new" ] && cp $d/downloaded $d/key || echo "STOP: this is not the new key, or not that key alone"
```

The commands for each system begin by showing the version this PC has now. Hold it against the
release notes: if it is one that was not Dino's, read "A PC that took a package from the old key".
The last commands fetch the module from its repository again, whatever version was there before.
With more than one module, run the commands for each of them; the line that deletes the old key then
says that the key is not there any more, which is right.

On Fedora:

```sh
rpm -q $m
for f in /etc/pki/rpm-gpg/RPM-GPG-KEY-$m /etc/pki/rpm-gpg/RPM-GPG-KEY-djshiye-$m; do
    [ ! -f $f ] || sudo install -m644 $d/key $f
done
sudo rpmkeys --delete $old
sudo rm -rf /var/cache/libdnf5/$m-* /var/cache/PackageKit/*/metadata/$m-* ~/.cache/libdnf5/$m-*
sudo dnf distro-sync --refresh -y $m
sudo dnf reinstall -y $m
```

On Ubuntu:

```sh
dpkg-query -W $m
for n in fedora-glass trayicons soundmix clipperino spawn wheelguard; do
    [ ! -f /usr/share/keyrings/$n.asc ] || sudo install -m644 $d/key /usr/share/keyrings/$n.asc
done
sudo sh -c 'rm -f /var/lib/apt/lists/djshiye.github.io_*'
sudo apt-get update
v=$(apt-cache madison $m | awk -F'|' '/djshiye\.github\.io/ { gsub(/ /, "", $2); print $2; exit }')
sudo apt-get install -y --reinstall --allow-downgrades $m=$v
```

On Arch:

```sh
pacman -Q $m
sudo pacman-key --delete $old
sudo pacman-key --add $d/key && sudo pacman-key --lsign-key $new
sudo sh -c "rm -f /var/lib/pacman/sync/$m.db /var/lib/pacman/sync/$m.db.sig /var/cache/pacman/pkg/$m-[0-9]*"
sudo pacman -Syu --noconfirm
sudo pacman -S --noconfirm $m/$m
```

### What this does not cover

- **A package file installed by hand** (`dnf install ./x.rpm`, `apt install ./x.deb`, `pacman -U`)
  is not held to the repository's key in the same way. Only install Elite and the modules from
  their repositories.
- **An older package installed again** brings the old copy of the key back with it. That repository
  is then refused on that PC until the install command runs once more.
- **Revoking the old key reaches no PC by itself.** The install command is what makes a PC forget it.
- **What a thief's package did while it was installed.** The install command replaces the package
  and says what it saw; it can't look into what that package did, and it can't see one that hid
  itself. See "A PC that took a package from the old key".

The move is by hand on purpose: if a PC took a new key from the website by itself, anyone who got
into the GitHub account could swap the key and ship their own packages.
