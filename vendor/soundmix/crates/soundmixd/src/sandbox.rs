//! Filesystem confinement with Landlock.
//!
//! The daemon reads desktop entries and the audio server's cookie, connects
//! to two Unix sockets, and does nothing else with the filesystem. Before the
//! async runtime starts, [`enter`] tells the kernel exactly that: every
//! filesystem right the `landlock` crate knows about is handled, and only
//! reading the application directories and the cookie is allowed back.
//!
//! Landlock needs no privileges and no user namespaces, so it works the same
//! in a systemd user unit on Fedora, Ubuntu and Arch. It is best effort: a
//! kernel without Landlock leaves the daemon unconfined, and an older kernel
//! enforces the rights it knows. The daemon never fails to start because of
//! the sandbox.
//!
//! Limits worth knowing: Landlock does not restrict `stat` and other metadata
//! calls, and its rules are bound to the files and directories that exist
//! when the sandbox is entered (an application directory created later stays
//! unreadable until the next start).

use std::{
    fmt, fs,
    path::{Path, PathBuf},
};

use landlock::{
    ABI, Access, AccessFs, AccessNet, BitFlags, CompatLevel, Compatible, LandlockStatus,
    PathBeneath, PathFd, RestrictionStatus, Ruleset, RulesetAttr, RulesetCreatedAttr, RulesetError,
    RulesetStatus, Scope,
};
use zbus::address::transport::{Transport, UnixSocket};

use crate::desktop;

/// The newest Landlock ABI this module was written and reviewed against. All
/// filesystem and network rights of this ABI are handled. Raise it only
/// after checking what the new rights mean for the daemon.
const TARGET_ABI: ABI = ABI::V10;
/// Most extra directories granted for symlinked desktop entries whose
/// targets lie outside every other granted directory (NixOS links each one
/// into its own `/nix/store` path). Each is one kernel rule.
const MAX_LINK_GRANTS: usize = 128;
/// zbus answers the standard `org.freedesktop.DBus.Peer.GetMachineId` call,
/// which every D-Bus peer is expected to implement, from these files, in this
/// order (`zbus::fdo::Peer`). Denied, the call fails with "permission denied".
/// Any process of the user can read them anyway.
const MACHINE_ID_FILES: [&str; 2] = ["/var/lib/dbus/machine-id", "/etc/machine-id"];
/// Most directory entries looked at while collecting symlinks.
const MAX_VISITED: usize = 16 * 1024;

/// How well the sandbox is enforced on this kernel.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Status {
    Full,
    /// Some rights are enforced; the reason says which are not.
    Partial(String),
    /// The daemon runs unconfined.
    Unconfined(String),
}

impl fmt::Display for Status {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Full => f.write_str("fully enforced"),
            Self::Partial(why) => write!(f, "partially enforced ({why})"),
            Self::Unconfined(why) => write!(f, "not enforced ({why})"),
        }
    }
}

/// Confines the calling thread, and every thread it creates afterwards, to
/// what the daemon needs. Call it on the main thread before any other thread
/// exists: threads that already exist are not affected.
pub fn enter() -> Status {
    let plan = Plan::build(&Inputs::from_env());
    for grant in &plan.grants {
        tracing::debug!(path = %grant.path.display(), right = ?grant.right, "sandbox grant");
    }
    if plan.skipped_links > 0 {
        tracing::warn!(
            skipped = plan.skipped_links,
            "too many symlinked desktop entries; some names and icons will be missing"
        );
    }
    let applied = apply(&plan);
    tracing::debug!(abi = ?applied.abi, "kernel Landlock ABI");
    applied.status
}

/// What the plan is computed from. Kept apart from the process environment so
/// tests can describe a fake system.
#[derive(Debug, Default)]
struct Inputs {
    /// The directories the desktop-entry scan reads.
    app_dirs: Vec<PathBuf>,
    /// The audio server's cookie, if one exists now.
    cookie: Option<PathBuf>,
    /// `~/.config/pulse`, to read a cookie PulseAudio creates later.
    pulse_config: Option<PathBuf>,
    /// Every path the audio socket may have, as `pulseaudio` looks for it.
    audio_sockets: Vec<PathBuf>,
    bus: Bus,
    /// The files zbus reads the machine id from.
    machine_id: Vec<PathBuf>,
}

/// Where the session bus is.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
enum Bus {
    Path(PathBuf),
    Abstract,
    /// TCP, or an address we do not understand.
    #[default]
    Other,
}

impl Inputs {
    fn from_env() -> Self {
        let home = std::env::var_os("HOME").map(PathBuf::from);
        Self {
            app_dirs: desktop::application_dirs(),
            cookie: pulseaudio::cookie_path_from_env(),
            pulse_config: home.map(|h| h.join(".config/pulse")),
            audio_sockets: audio_socket_candidates(),
            bus: session_bus(),
            machine_id: MACHINE_ID_FILES.iter().map(PathBuf::from).collect(),
        }
    }
}

/// The candidates `pulseaudio::socket_path_from_env` tries, in its order.
/// That function only returns one that exists, and the server may be down
/// right now, so the list is rebuilt here.
fn audio_socket_candidates() -> Vec<PathBuf> {
    let var = |name| std::env::var_os(name).filter(|v| !v.is_empty());
    let mut out = Vec::new();
    if let Some(server) = std::env::var("PULSE_SERVER").ok()
        && let Some(path) = server.strip_prefix("unix:")
    {
        out.push(PathBuf::from(path));
    }
    for name in ["PULSE_RUNTIME_PATH", "XDG_RUNTIME_DIR"] {
        if let Some(dir) = var(name) {
            out.push(PathBuf::from(dir).join("pulse/native"));
        }
    }
    out
}

/// The session bus address, parsed by zbus exactly as it will connect.
fn session_bus() -> Bus {
    let Ok(address) = zbus::Address::session() else {
        return Bus::Other;
    };
    match address.transport() {
        Transport::Unix(unix) => match unix.path() {
            UnixSocket::File(path) => Bus::Path(path.clone()),
            UnixSocket::Abstract(_) => Bus::Abstract,
            _ => Bus::Other,
        },
        _ => Bus::Other,
    }
}

/// One rule: a file or directory and what may be done beneath it.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Grant {
    path: PathBuf,
    right: Right,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Right {
    /// Read files and list directories beneath.
    ReadTree,
    /// Read files beneath, but list nothing.
    ReadFiles,
    /// Connect to Unix sockets beneath (Landlock ABI 9 and later).
    ConnectUnix,
}

impl Right {
    fn access(self) -> BitFlags<AccessFs> {
        match self {
            Self::ReadTree => AccessFs::ReadFile | AccessFs::ReadDir,
            Self::ReadFiles => AccessFs::ReadFile.into(),
            Self::ConnectUnix => AccessFs::ResolveUnix.into(),
        }
    }
}

#[derive(Debug, Default)]
struct Plan {
    grants: Vec<Grant>,
    /// False when the session bus is not a Unix socket we can name. Socket
    /// connections are then left alone rather than risk cutting the bus.
    restrict_connect: bool,
    /// Grants added for symlink targets, counted against [`MAX_LINK_GRANTS`].
    link_grants: usize,
    /// Symlinked desktop entries not granted because of [`MAX_LINK_GRANTS`].
    skipped_links: usize,
}

impl Plan {
    fn build(inputs: &Inputs) -> Self {
        let mut plan = Self {
            restrict_connect: matches!(inputs.bus, Bus::Path(_) | Bus::Abstract),
            ..Self::default()
        };
        plan.add_app_dirs(&inputs.app_dirs);
        plan.add_cookie(inputs.cookie.as_deref(), inputs.pulse_config.as_deref());
        plan.add_sockets(&inputs.audio_sockets, &inputs.bus);
        for file in &inputs.machine_id {
            if let Ok(file) = fs::canonicalize(file)
                && file.is_file()
            {
                plan.add(file, Right::ReadFiles);
            }
        }
        plan
    }

    fn add(&mut self, path: PathBuf, right: Right) {
        let grant = Grant { path, right };
        if !self.grants.contains(&grant) {
            self.grants.push(grant);
        }
    }

    fn add_app_dirs(&mut self, app_dirs: &[PathBuf]) {
        let roots: Vec<PathBuf> = app_dirs
            .iter()
            .filter_map(|dir| fs::canonicalize(dir).ok())
            .filter(|dir| dir.is_dir())
            .collect();
        for root in &roots {
            self.add(root.clone(), Right::ReadTree);
        }
        // Flatpak exports are symlinks into the installation's `app` tree,
        // through `current` and `active` links that change on every update.
        // Granting the `app` tree keeps apps installed or updated later
        // readable. Read files only: nothing there needs listing.
        for dir in app_dirs {
            if dir.ends_with("flatpak/exports/share/applications")
                && let Some(installation) = dir.ancestors().nth(3)
                && let Ok(apps) = fs::canonicalize(installation.join("app"))
                && apps.is_dir()
            {
                self.add(apps, Right::ReadFiles);
            }
        }
        // Landlock checks the file a symlink resolves to, so any other
        // symlinked entry needs its target's directory granted too.
        let mut visited = 0;
        for root in &roots {
            self.add_link_targets(root, 0, &mut visited);
        }
    }

    /// Walks `dir` the way the desktop scan does and grants the targets of
    /// symlinks that point outside everything granted so far.
    fn add_link_targets(&mut self, dir: &Path, depth: usize, visited: &mut usize) {
        let Ok(entries) = fs::read_dir(dir) else {
            return;
        };
        // Sorted, so the same directory always gives the same rules (the
        // order of `read_dir` depends on the filesystem).
        let mut entries: Vec<fs::DirEntry> = entries.flatten().take(MAX_VISITED).collect();
        entries.sort_by_key(fs::DirEntry::file_name);
        for entry in entries {
            *visited += 1;
            if *visited > MAX_VISITED {
                return;
            }
            let path = entry.path();
            let is_link = entry.file_type().is_ok_and(|t| t.is_symlink());
            let Ok(target) = fs::canonicalize(&path) else {
                continue; // dangling
            };
            let is_dir = target.is_dir();
            if is_link {
                let (needed, right) = if is_dir {
                    (target.clone(), Right::ReadTree)
                } else if let Some(parent) = target.parent() {
                    (parent.to_path_buf(), Right::ReadFiles)
                } else {
                    continue;
                };
                if !self.covers(&target, is_dir) {
                    if self.link_grants < MAX_LINK_GRANTS {
                        self.add(needed, right);
                        self.link_grants += 1;
                    } else {
                        self.skipped_links += 1;
                        continue;
                    }
                }
            }
            if is_dir && depth < desktop::MAX_DEPTH {
                self.add_link_targets(&path, depth + 1, visited);
            }
        }
    }

    /// Whether `target` is already readable (and listable, for directories).
    fn covers(&self, target: &Path, is_dir: bool) -> bool {
        self.grants.iter().any(|g| {
            target.starts_with(&g.path)
                && match g.right {
                    Right::ReadTree => true,
                    Right::ReadFiles => !is_dir,
                    Right::ConnectUnix => false,
                }
        })
    }

    fn add_cookie(&mut self, cookie: Option<&Path>, pulse_config: Option<&Path>) {
        let Some(cookie) = cookie.and_then(|c| fs::canonicalize(c).ok()) else {
            // No cookie yet. PulseAudio writes one to `~/.config/pulse` when
            // it first starts; allow reading files there (never listing, never
            // the rest of `~/.config`) so a later reconnect can use it.
            if let Some(dir) = pulse_config.and_then(|d| fs::canonicalize(d).ok())
                && dir.is_dir()
            {
                self.add(dir, Right::ReadFiles);
            }
            return;
        };
        match cookie.parent() {
            // `~/.config/pulse/cookie`: PulseAudio may replace the file, which
            // would drop a rule bound to the old one, so grant its directory.
            Some(dir) if dir.file_name().is_some_and(|n| n == "pulse") => {
                self.add(dir.to_path_buf(), Right::ReadFiles);
            }
            // `~/.pulse-cookie` or `$PULSE_COOKIE`: the file alone.
            _ => self.add(cookie, Right::ReadFiles),
        }
    }

    /// Socket connections. Checked against the kernel's Landlock
    /// documentation (userspace-api/landlock, Linux 7.4-rc7 edition): ABIs 1
    /// to 8 do not mediate `connect(2)` to pathname Unix sockets at all. ABI 9
    /// (Linux 7.1) added `LANDLOCK_ACCESS_FS_RESOLVE_UNIX`, which does (and
    /// `sendmsg(2)` with an address), so on those kernels the two sockets the
    /// daemon uses must be granted here. Abstract sockets are not files; only
    /// the abstract-socket scope, which we do not set, would cover them.
    /// Older kernels drop these rules.
    fn add_sockets(&mut self, audio_sockets: &[PathBuf], bus: &Bus) {
        if !self.restrict_connect {
            return;
        }
        // The audio server removes and recreates its socket when it restarts,
        // and a rule on the old socket would not match the new one. So grant
        // the socket's directory (`$XDG_RUNTIME_DIR/pulse`), which outlives
        // restarts. If that directory does not exist yet (no server has ever
        // run), grant its parent, normally `$XDG_RUNTIME_DIR`; never higher.
        for socket in audio_sockets {
            let Some(dir) = socket.parent() else {
                continue;
            };
            let existing = [Some(dir), dir.parent()]
                .into_iter()
                .flatten()
                .find_map(|d| fs::canonicalize(d).ok().filter(|d| d.is_dir()));
            if let Some(dir) = existing {
                self.add(dir, Right::ConnectUnix);
            }
        }
        // The session bus is connected once, at startup, so the socket file
        // itself is enough. Abstract sockets are not files and are not
        // mediated by this right.
        if let Bus::Path(path) = bus
            && let Ok(path) = fs::canonicalize(path)
        {
            self.add(path, Right::ConnectUnix);
        }
    }
}

/// The result of [`apply`]: the status and, for tests, the kernel's ABI.
#[derive(Debug)]
struct Applied {
    status: Status,
    /// The effective Landlock ABI number, when Landlock is available.
    abi: Option<u32>,
}

/// Restricts the calling thread. Irreversible.
fn apply(plan: &Plan) -> Applied {
    match restrict(plan) {
        Ok(restriction) => {
            let abi = match restriction.landlock {
                LandlockStatus::Available { effective_abi, .. } => abi_number(effective_abi),
                _ => None,
            };
            Applied {
                status: describe(&restriction, plan, abi),
                abi,
            }
        }
        Err(error) => Applied {
            status: Status::Unconfined(error.to_string()),
            abi: None,
        },
    }
}

fn restrict(plan: &Plan) -> Result<RestrictionStatus, RulesetError> {
    let mut fs_rights = AccessFs::from_all(TARGET_ABI);
    if !plan.restrict_connect {
        fs_rights &= !AccessFs::ResolveUnix;
    }
    let mut ruleset = Ruleset::default()
        // Older kernels enforce what they know; no kernel stops the daemon.
        .set_compatibility(CompatLevel::BestEffort)
        .handle_access(fs_rights)?;
    if plan.restrict_connect {
        // The daemon uses no network. Handling the TCP (and, from ABI 10,
        // UDP) rights without any rule denies every bind and connect. Skipped
        // when the session bus could be a TCP address.
        ruleset = ruleset.handle_access(AccessNet::from_all(TARGET_ABI))?;
    }
    // The daemon never signals another process. Abstract Unix sockets are
    // deliberately not scoped: the session bus is an abstract socket on some
    // systems, and that scope would cut the daemon off from it.
    let mut created = ruleset.scope(Scope::Signal)?.create()?;
    for grant in &plan.grants {
        // A path that vanished since the plan was made is simply not granted.
        if let Ok(fd) = PathFd::new(&grant.path) {
            created = created.add_rule(PathBeneath::new(fd, grant.right.access()))?;
        }
    }
    // Also sets no_new_privs, which the systemd unit sets anyway: the daemon
    // executes nothing.
    created.restrict_self()
}

fn describe(restriction: &RestrictionStatus, plan: &Plan, abi: Option<u32>) -> Status {
    const BUS_NOTE: &str = "the session bus is not a Unix socket path, so socket and network \
                            connections are not restricted";
    match restriction.ruleset {
        RulesetStatus::FullyEnforced if plan.restrict_connect => Status::Full,
        RulesetStatus::FullyEnforced => Status::Partial(BUS_NOTE.to_owned()),
        RulesetStatus::PartiallyEnforced => {
            let mut why = match abi {
                Some(abi) => format!(
                    "this kernel has Landlock ABI {abi}; rights added in later versions are not \
                     enforced"
                ),
                None => "some rights are not supported by this kernel".to_owned(),
            };
            if !plan.restrict_connect {
                why = format!("{why}; {BUS_NOTE}");
            }
            Status::Partial(why)
        }
        RulesetStatus::NotEnforced => Status::Unconfined(match restriction.landlock {
            LandlockStatus::NotEnabled => "Landlock is not enabled in this kernel".to_owned(),
            LandlockStatus::NotImplemented => "this kernel has no Landlock support".to_owned(),
            LandlockStatus::Available { .. } => "the kernel refused the ruleset".to_owned(),
        }),
    }
}

/// `ABI` is non-exhaustive and cannot be cast; its debug form is `V7`.
fn abi_number(abi: ABI) -> Option<u32> {
    format!("{abi:?}").strip_prefix('V')?.parse().ok()
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

    use std::{
        io::{ErrorKind, Read},
        os::unix::{
            fs::symlink,
            net::{UnixListener, UnixStream},
        },
        sync::atomic::{AtomicU32, Ordering},
    };

    use super::*;

    static NEXT_DIR: AtomicU32 = AtomicU32::new(0);

    /// A fresh, canonical directory under the system temp dir.
    struct TempDir(PathBuf);

    impl TempDir {
        fn new() -> Self {
            let dir = std::env::temp_dir().join(format!(
                "soundmixd-sandbox-{}-{}",
                std::process::id(),
                NEXT_DIR.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir_all(&dir).unwrap();
            Self(fs::canonicalize(dir).unwrap())
        }

        fn path(&self, relative: &str) -> PathBuf {
            self.0.join(relative)
        }

        fn file(&self, relative: &str) -> PathBuf {
            let path = self.path(relative);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(&path, "[Desktop Entry]\nName=x\n").unwrap();
            path
        }

        fn dir(&self, relative: &str) -> PathBuf {
            let path = self.path(relative);
            fs::create_dir_all(&path).unwrap();
            path
        }

        fn link(&self, target: &str, relative: &str) -> PathBuf {
            let path = self.path(relative);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            symlink(target, &path).unwrap();
            path
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn grant(path: PathBuf, right: Right) -> Grant {
        Grant { path, right }
    }

    #[test]
    fn grants_app_dirs_and_the_targets_of_symlinked_entries() {
        let t = TempDir::new();
        let apps = t.dir("share/applications");
        t.file("share/applications/plain.desktop");
        t.file("share/applications/kde/nested.desktop");
        // A file link pointing elsewhere: its directory is granted, files only.
        t.file("elsewhere/apps/x.desktop");
        t.link(
            "../../elsewhere/apps/x.desktop",
            "share/applications/x.desktop",
        );
        // A second link into the same directory adds nothing.
        t.file("elsewhere/apps/y.desktop");
        t.link(
            "../../elsewhere/apps/y.desktop",
            "share/applications/y.desktop",
        );
        // A directory link: the directory itself, listable.
        t.file("linked-dir/z.desktop");
        t.link("../../linked-dir", "share/applications/sub");
        // A link deeper than the scan goes is not followed.
        t.file("too-deep/w.desktop");
        t.link(
            "../../../../too-deep/w.desktop",
            "share/applications/a/b/c/w.desktop",
        );
        // Links inside the granted tree, and dangling links, add nothing.
        t.link("plain.desktop", "share/applications/alias.desktop");
        t.link(
            "../../nowhere/n.desktop",
            "share/applications/dangling.desktop",
        );
        t.file("secret/passwords");

        let plan = Plan::build(&Inputs {
            app_dirs: vec![apps.clone(), t.path("missing/applications")],
            ..Inputs::default()
        });
        assert_eq!(
            plan.grants,
            [
                grant(apps, Right::ReadTree),
                // In name order of the links, whatever the filesystem's order.
                grant(t.path("linked-dir"), Right::ReadTree),
                grant(t.path("elsewhere/apps"), Right::ReadFiles),
            ]
        );
        assert_eq!(plan.skipped_links, 0);
        assert!(!plan.restrict_connect, "default bus is `Other`");
    }

    #[test]
    fn a_symlinked_app_dir_is_granted_where_it_resolves() {
        let t = TempDir::new();
        let real = t.dir("store/abc-system/share/applications");
        t.link("store/abc-system/share", "current");
        let plan = Plan::build(&Inputs {
            app_dirs: vec![t.path("current/applications")],
            ..Inputs::default()
        });
        assert_eq!(plan.grants, [grant(real, Right::ReadTree)]);
    }

    #[test]
    fn flatpak_app_trees_cover_their_exports() {
        let t = TempDir::new();
        let exports = t.dir("flatpak/exports/share/applications");
        t.file("flatpak/app/org.a.A/x86_64/stable/abc/export/share/applications/org.a.A.desktop");
        t.link("x86_64/stable/abc", "flatpak/app/org.a.A/current");
        t.link(
            "../../../app/org.a.A/current/export/share/applications/org.a.A.desktop",
            "flatpak/exports/share/applications/org.a.A.desktop",
        );
        let plan = Plan::build(&Inputs {
            app_dirs: vec![exports.clone()],
            ..Inputs::default()
        });
        assert_eq!(
            plan.grants,
            [
                grant(exports, Right::ReadTree),
                grant(t.path("flatpak/app"), Right::ReadFiles),
            ]
        );
    }

    #[test]
    fn link_grants_are_capped() {
        let t = TempDir::new();
        let apps = t.dir("applications");
        let total = MAX_LINK_GRANTS + 10;
        for i in 0..total {
            t.file(&format!("store/{i}/app.desktop"));
            t.link(
                &format!("../store/{i}/app.desktop"),
                &format!("applications/app{i}.desktop"),
            );
        }
        let plan = Plan::build(&Inputs {
            app_dirs: vec![apps],
            ..Inputs::default()
        });
        assert_eq!(plan.grants.len(), 1 + MAX_LINK_GRANTS);
        assert_eq!(plan.skipped_links, total - MAX_LINK_GRANTS);
        assert!(
            plan.grants
                .iter()
                .skip(1)
                .all(|g| g.right == Right::ReadFiles && g.path.starts_with(t.path("store")))
        );
    }

    #[test]
    fn the_cookie_file_or_its_pulse_directory_only() {
        let t = TempDir::new();
        let cookie = t.file("home/.config/pulse/cookie");
        let plan = Plan::build(&Inputs {
            cookie: Some(cookie),
            pulse_config: Some(t.path("home/.config/pulse")),
            ..Inputs::default()
        });
        assert_eq!(
            plan.grants,
            [grant(t.path("home/.config/pulse"), Right::ReadFiles)]
        );

        let legacy = t.file("home/.pulse-cookie");
        let plan = Plan::build(&Inputs {
            cookie: Some(legacy.clone()),
            ..Inputs::default()
        });
        assert_eq!(plan.grants, [grant(legacy, Right::ReadFiles)]);

        // No cookie yet: the pulse directory if it exists, else nothing.
        let plan = Plan::build(&Inputs {
            pulse_config: Some(t.path("home/.config/pulse")),
            ..Inputs::default()
        });
        assert_eq!(
            plan.grants,
            [grant(t.path("home/.config/pulse"), Right::ReadFiles)]
        );
        let plan = Plan::build(&Inputs {
            pulse_config: Some(t.path("home/.config/none")),
            ..Inputs::default()
        });
        assert_eq!(plan.grants, vec![]);
    }

    #[test]
    fn sockets_get_connect_rights_on_their_directories() {
        let t = TempDir::new();
        let runtime = t.dir("run");
        t.dir("run/pulse");
        let bus = t.file("run/bus");
        let plan = Plan::build(&Inputs {
            audio_sockets: vec![
                t.path("run/pulse/native"),
                // Server never started: fall back one level, no further.
                t.path("other/pulse/native"),
                t.path("gone/deeper/pulse/native"),
            ],
            bus: Bus::Path(bus.clone()),
            ..Inputs::default()
        });
        assert!(plan.restrict_connect);
        assert_eq!(
            plan.grants,
            [
                grant(runtime.join("pulse"), Right::ConnectUnix),
                grant(bus, Right::ConnectUnix),
            ]
        );
        t.dir("other");
        let plan = Plan::build(&Inputs {
            audio_sockets: vec![t.path("other/pulse/native")],
            bus: Bus::Abstract,
            ..Inputs::default()
        });
        assert!(plan.restrict_connect);
        assert_eq!(plan.grants, [grant(t.path("other"), Right::ConnectUnix)]);

        // A TCP or unknown bus: connections are left alone entirely.
        let plan = Plan::build(&Inputs {
            audio_sockets: vec![t.path("run/pulse/native")],
            bus: Bus::Other,
            ..Inputs::default()
        });
        assert!(!plan.restrict_connect);
        assert_eq!(plan.grants, vec![]);
    }

    #[test]
    fn the_machine_id_files_only() {
        let t = TempDir::new();
        let etc = t.file("etc/machine-id");
        t.link("../../etc/machine-id", "var/dbus/machine-id");
        t.file("etc/passwd");
        let plan = Plan::build(&Inputs {
            machine_id: vec![
                t.path("var/dbus/machine-id"),
                etc.clone(),
                t.path("missing"),
            ],
            ..Inputs::default()
        });
        assert_eq!(plan.grants, [grant(etc, Right::ReadFiles)]);
    }

    #[test]
    fn rights_are_read_only() {
        for right in [Right::ReadTree, Right::ReadFiles] {
            let access = right.access();
            assert!(access.contains(AccessFs::ReadFile));
            assert!((access & !(AccessFs::ReadFile | AccessFs::ReadDir)).is_empty());
        }
        assert_eq!(Right::ConnectUnix.access(), AccessFs::ResolveUnix);
        assert_eq!(abi_number(ABI::V7), Some(7));
        assert_eq!(abi_number(ABI::V10), Some(10));
    }

    fn denied<T: fmt::Debug>(result: std::io::Result<T>, what: &str) {
        match result {
            Err(e) if e.kind() == ErrorKind::PermissionDenied => {}
            other => panic!("{what}: expected permission denied, got {other:?}"),
        }
    }

    /// Enters a real sandbox in a fresh thread (the restriction cannot be
    /// undone, and it only applies to that thread and the threads it starts)
    /// and checks what it allows.
    #[test]
    fn the_sandbox_is_enforced() {
        let t = TempDir::new();
        let allowed = t.file("apps/allowed.desktop");
        let audio_dir = t.dir("run/pulse");
        let audio = UnixListener::bind(audio_dir.join("native")).unwrap();
        let other_dir = t.dir("elsewhere");
        let other = UnixListener::bind(other_dir.join("sock")).unwrap();
        let plan = Plan::build(&Inputs {
            app_dirs: vec![t.path("apps")],
            audio_sockets: vec![audio_dir.join("native")],
            bus: Bus::Abstract,
            ..Inputs::default()
        });
        let scratch = t.path("apps/new-file");

        let sandboxed = std::thread::spawn(move || {
            let applied = apply(&plan);
            let abi = match (&applied.status, applied.abi) {
                (Status::Unconfined(_), _) | (_, None) => return Err(applied.status),
                (_, Some(abi)) => abi,
            };

            assert!(fs::read_to_string(&allowed).is_ok(), "granted file");
            assert!(
                fs::read_dir(allowed.parent().unwrap()).is_ok(),
                "granted dir"
            );
            denied(fs::File::open("/etc/passwd"), "/etc/passwd");
            denied(fs::read_dir("/"), "listing /");
            denied(fs::File::create(&scratch), "creating a file");
            denied(
                fs::OpenOptions::new().append(true).open(&allowed),
                "writing a granted file",
            );

            // Threads started now inherit the restriction, which is what
            // makes tokio's blocking pool (desktop scan, cookie) confined.
            let inner = std::thread::spawn(|| fs::File::open("/etc/passwd").map(drop));
            denied(inner.join().unwrap(), "/etc/passwd from a child thread");
            let runtime = tokio::runtime::Builder::new_current_thread()
                .build()
                .unwrap();
            let blocking = runtime
                .block_on(async {
                    tokio::task::spawn_blocking(|| {
                        let mut text = String::new();
                        fs::File::open("/etc/passwd")?.read_to_string(&mut text)
                    })
                    .await
                })
                .unwrap();
            denied(blocking, "/etc/passwd from tokio's blocking pool");

            // The audio socket's directory is granted for connecting.
            assert!(UnixStream::connect(audio_dir.join("native")).is_ok());
            // Elsewhere, connecting is mediated only from ABI 9.
            let elsewhere = UnixStream::connect(other_dir.join("sock"));
            if abi >= 9 {
                denied(elsewhere, "a socket outside the granted directories");
            } else {
                assert!(elsewhere.is_ok(), "ABI {abi} does not mediate connect");
            }
            // No network from ABI 4.
            let tcp = std::net::TcpListener::bind("127.0.0.1:0");
            if abi >= 4 {
                denied(tcp, "binding a TCP port");
            }
            Ok((applied.status, abi))
        });
        let outcome = sandboxed.join().unwrap();
        drop((audio, other));
        match outcome {
            Ok((status, abi)) => println!("sandbox enforced, Landlock ABI {abi}: {status}"),
            Err(status) => {
                not_enforced(&status);
                return;
            }
        }
        // The test thread itself is untouched.
        assert!(fs::File::open("/etc/passwd").is_ok());
    }

    /// A kernel without Landlock cannot run these tests. That is a skip on a
    /// developer's machine, and a failure where the kernel is known to have
    /// it (CI sets `EXPECT_SANDBOX=1`), so a sandbox that silently stopped
    /// working cannot pass.
    fn not_enforced(status: &Status) {
        assert!(
            std::env::var_os("EXPECT_SANDBOX").is_none(),
            "EXPECT_SANDBOX is set, but the sandbox is {status}"
        );
        println!("SKIPPED: kernel does not enforce Landlock ({status})");
    }

    const PROBE_ENV: &str = "SOUNDMIX_SANDBOX_PROBE";
    const PROBE_UNCONFINED: i32 = 3;

    /// The independent check: a separate process enters the sandbox exactly
    /// as the daemon does (`enter()`, with the plan built from the real
    /// environment), and the verdict comes from what the kernel then refuses,
    /// not from what the daemon says about itself.
    #[test]
    fn a_process_in_the_real_sandbox_cannot_reach_outside_it() {
        let t = TempDir::new();
        let outside = t.file("outside.txt");
        let me = std::env::current_exe().unwrap();
        let child = std::process::Command::new(me)
            .args(["--exact", "sandbox::tests::probe_child", "--nocapture"])
            .args(["--test-threads", "1"])
            .env(PROBE_ENV, &outside)
            .output()
            .unwrap();
        let said = String::from_utf8_lossy(&child.stdout);
        if child.status.code() == Some(PROBE_UNCONFINED) {
            not_enforced(&Status::Unconfined(said.trim().to_owned()));
            return;
        }
        assert!(
            child.status.success(),
            "the sandboxed process reached something it should not:\n{said}\n{}",
            String::from_utf8_lossy(&child.stderr)
        );
        assert!(
            said.contains("probe passed"),
            "the probe did not run: {said}"
        );
        // The file was there to be read all along: this process still can.
        assert!(fs::read_to_string(&outside).is_ok());
    }

    /// The other half of the test above. It does nothing in a normal test
    /// run; started by that test, it confines itself and tries the doors.
    #[test]
    fn probe_child() {
        let Some(outside) = std::env::var_os(PROBE_ENV).map(PathBuf::from) else {
            return;
        };
        assert!(fs::read_to_string(&outside).is_ok(), "readable before");
        let status = enter();
        if let Status::Unconfined(why) = &status {
            println!("{why}");
            std::process::exit(PROBE_UNCONFINED);
        }
        // A file of the user's that the daemon has no business with.
        denied(fs::read_to_string(&outside), "a file outside the sandbox");
        denied(fs::File::open("/etc/passwd"), "/etc/passwd");
        denied(fs::read_dir("/"), "listing /");
        denied(
            fs::read_dir(outside.parent().unwrap()),
            "listing a temp dir",
        );
        denied(
            fs::File::create(outside.with_extension("new")),
            "creating a file",
        );
        // No program can be started from inside.
        denied(
            std::process::Command::new("/bin/true").status(),
            "starting a program",
        );
        println!("probe passed: {status}");
    }
}
