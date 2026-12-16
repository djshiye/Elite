//! A small, read-only index of installed desktop entries.
//!
//! Audio streams often identify themselves poorly ("spotify", no icon). The
//! matching `.desktop` file has the proper name and icon, so we look it up.
//! Only the standard XDG application directories are read, files are size
//! capped, and nothing from them is ever executed.

use std::{
    collections::HashMap,
    env, fs,
    path::{Path, PathBuf},
};

use crate::model::{AppHints, DesktopMatch, clean_text};

const MAX_FILE_BYTES: u64 = 64 * 1024;
const MAX_ENTRIES: usize = 4096;
/// How deep below an application directory the scan goes. The sandbox
/// follows symlinks to the same depth.
pub(crate) const MAX_DEPTH: usize = 2;

/// An immutable snapshot of the installed desktop entries. Looking things up
/// never touches the disk; [`DesktopIndex::scan`] does, and is meant to run
/// off the engine task.
#[derive(Debug, Default)]
pub struct DesktopIndex {
    entries: Vec<DesktopMatch>,
    /// Lower-cased lookup key to position in `entries`.
    keys: HashMap<String, usize>,
}

impl DesktopIndex {
    /// Reads every desktop entry in the standard directories. Blocking.
    #[must_use]
    pub fn scan() -> Self {
        let mut index = Self::default();
        let locales = locale_candidates(
            env::var("LC_ALL")
                .ok()
                .filter(|v| !v.is_empty())
                .or_else(|| env::var("LC_MESSAGES").ok().filter(|v| !v.is_empty()))
                .or_else(|| env::var("LANG").ok())
                .as_deref()
                .unwrap_or_default(),
        );
        for dir in application_dirs() {
            index.scan_dir(&dir, &dir, 0, &locales);
        }
        tracing::debug!(entries = index.entries.len(), "desktop entries indexed");
        index
    }

    /// Finds the desktop entry for a stream.
    #[must_use]
    pub fn lookup(&self, hints: &AppHints) -> Option<DesktopMatch> {
        [
            &hints.app_id,
            &hints.binary,
            &hints.icon_name,
            &hints.app_name,
        ]
        .into_iter()
        .filter(|c| !c.is_empty())
        .find_map(|c| self.keys.get(&c.to_lowercase()))
        .and_then(|&i| self.entries.get(i))
        .cloned()
    }

    fn scan_dir(&mut self, root: &Path, dir: &Path, depth: usize, locales: &[String]) {
        let Ok(read_dir) = fs::read_dir(dir) else {
            return;
        };
        for entry in read_dir.flatten() {
            if self.entries.len() >= MAX_ENTRIES {
                return;
            }
            let path = entry.path();
            // `metadata` follows symlinks: Flatpak exports are symlinks.
            let Ok(meta) = fs::metadata(&path) else {
                continue;
            };
            if meta.is_dir() {
                if depth < MAX_DEPTH {
                    self.scan_dir(root, &path, depth + 1, locales);
                }
            } else if meta.is_file()
                && meta.len() <= MAX_FILE_BYTES
                && path.extension().is_some_and(|e| e == "desktop")
                && let Some(id) = desktop_id(root, &path)
                && let Ok(text) = fs::read_to_string(&path)
                && let Some(parsed) = parse_entry(&text, locales)
            {
                self.insert(id, parsed);
            }
        }
    }

    fn insert(&mut self, id: String, parsed: ParsedEntry) {
        let position = self.entries.len();
        let mut keys = vec![id.to_lowercase()];
        // "org.mozilla.firefox" is also findable as "firefox".
        if let Some(last) = id.rsplit('.').next() {
            keys.push(last.to_lowercase());
        }
        keys.extend(parsed.wm_class.iter().map(|s| s.to_lowercase()));
        keys.extend(parsed.exec_binary.iter().map(|s| s.to_lowercase()));
        keys.push(parsed.name.to_lowercase());

        self.entries.push(DesktopMatch {
            id,
            name: parsed.name,
            // `Icon=` may also be a file path. Clients get themed names only.
            icon: Some(parsed.icon)
                .filter(|i| !i.contains('/'))
                .unwrap_or_default(),
        });
        for key in keys {
            // Earlier directories take precedence, as in the XDG spec.
            if !key.is_empty() {
                self.keys.entry(key).or_insert(position);
            }
        }
    }
}

/// The desktop-file id: path below the applications directory with `/`
/// replaced by `-`, without the extension.
fn desktop_id(root: &Path, path: &Path) -> Option<String> {
    let relative = path.strip_prefix(root).ok()?.with_extension("");
    let id = relative
        .components()
        .map(|c| c.as_os_str().to_string_lossy())
        .collect::<Vec<_>>()
        .join("-");
    let id = clean_text(&id);
    (!id.is_empty()).then_some(id)
}

/// The directories [`DesktopIndex::scan`] reads, most important first. The
/// sandbox grants read access to exactly these (see `sandbox.rs`).
pub(crate) fn application_dirs() -> Vec<PathBuf> {
    let home = env::var_os("HOME").map(PathBuf::from);
    let data_home = env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .or_else(|| home.as_ref().map(|h| h.join(".local/share")));
    let data_dirs = env::var("XDG_DATA_DIRS")
        .ok()
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| "/usr/local/share:/usr/share".to_owned());

    let mut dirs: Vec<PathBuf> = Vec::new();
    dirs.extend(data_home);
    dirs.extend(
        data_dirs
            .split(':')
            .map(PathBuf::from)
            .filter(|p| p.is_absolute()),
    );
    // Flatpak and Snap exports, in case the service environment lacks them.
    dirs.extend(home.map(|h| h.join(".local/share/flatpak/exports/share")));
    dirs.push(PathBuf::from("/var/lib/flatpak/exports/share"));
    dirs.push(PathBuf::from("/var/lib/snapd/desktop"));

    let mut seen = Vec::new();
    for dir in dirs {
        let apps = dir.join("applications");
        if !seen.contains(&apps) {
            seen.push(apps);
        }
    }
    seen
}

#[derive(Debug, PartialEq, Eq)]
struct ParsedEntry {
    name: String,
    icon: String,
    wm_class: Option<String>,
    exec_binary: Option<String>,
}

/// The `Name[...]` suffixes to try for a locale such as `de_DE.UTF-8@euro`,
/// most specific first, as the Desktop Entry specification orders them.
fn locale_candidates(locale: &str) -> Vec<String> {
    let (rest, modifier) = match locale.split_once('@') {
        Some((rest, modifier)) => (rest, Some(modifier)),
        None => (locale, None),
    };
    let rest = rest.split('.').next().unwrap_or_default();
    let (lang, country) = match rest.split_once('_') {
        Some((lang, country)) => (lang, Some(country)),
        None => (rest, None),
    };
    let plain = |s: &str| !s.is_empty() && s.chars().all(|c| c.is_ascii_alphanumeric());
    if !plain(lang) || lang == "C" || lang == "POSIX" {
        return Vec::new();
    }
    let country = country.filter(|c| plain(c));
    let modifier = modifier.filter(|m| plain(m));
    let mut out = Vec::new();
    if let (Some(c), Some(m)) = (country, modifier) {
        out.push(format!("{lang}_{c}@{m}"));
    }
    if let Some(c) = country {
        out.push(format!("{lang}_{c}"));
    }
    if let Some(m) = modifier {
        out.push(format!("{lang}@{m}"));
    }
    out.push(lang.to_owned());
    out
}

/// Parses the `[Desktop Entry]` group. Returns `None` for entries that are not
/// applications or have no name. `locales` picks the translated name.
fn parse_entry(text: &str, locales: &[String]) -> Option<ParsedEntry> {
    let mut in_group = false;
    let (mut name, mut icon, mut wm_class, mut exec, mut kind) = (None, None, None, None, None);
    // Best translated name so far, with its rank in `locales` (lower is better).
    let mut translated: Option<(usize, String)> = None;

    for line in text.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            if in_group {
                break;
            }
            in_group = line == "[Desktop Entry]";
            continue;
        }
        if !in_group || line.starts_with('#') {
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        let value = clean_text(value);
        match key.trim() {
            "Name" => name = Some(value),
            "Icon" => icon = Some(value),
            "StartupWMClass" => wm_class = Some(value),
            "Exec" => exec = Some(value),
            "Type" => kind = Some(value),
            key => {
                if let Some(locale) = key.strip_prefix("Name[").and_then(|k| k.strip_suffix(']'))
                    && let Some(rank) = locales.iter().position(|l| l == locale)
                    && translated.as_ref().is_none_or(|(best, _)| rank < *best)
                    && !value.is_empty()
                {
                    translated = Some((rank, value));
                }
            }
        }
    }

    if kind.as_deref().is_some_and(|k| k != "Application") {
        return None;
    }
    let name = translated
        .map(|(_, name)| name)
        .or(name)
        .filter(|n| !n.is_empty())?;
    Some(ParsedEntry {
        name,
        icon: icon.unwrap_or_default(),
        wm_class: wm_class.filter(|s| !s.is_empty()),
        exec_binary: exec.as_deref().and_then(exec_binary),
    })
}

/// The program name of an `Exec=` line, skipping `env VAR=value` prefixes.
/// Wrappers such as `flatpak run` are ignored because they say nothing about
/// the app.
fn exec_binary(exec: &str) -> Option<String> {
    let program = exec_words(exec)
        .into_iter()
        .find(|word| word != "env" && !word.contains('='))?;
    let base = program.rsplit('/').next()?;
    let generic = [
        "flatpak",
        "snap",
        "sh",
        "bash",
        "python",
        "python3",
        "java",
        "gapplication",
    ];
    (!base.is_empty() && !generic.contains(&base)).then(|| base.to_owned())
}

/// Splits an `Exec=` value into words, honouring double quotes.
fn exec_words(exec: &str) -> Vec<String> {
    let mut words = Vec::new();
    let mut current = String::new();
    let mut quoted = false;
    for c in exec.chars() {
        match c {
            '"' => quoted = !quoted,
            c if c.is_whitespace() && !quoted => {
                if !current.is_empty() {
                    words.push(std::mem::take(&mut current));
                }
            }
            c => current.push(c),
        }
    }
    if !current.is_empty() {
        words.push(current);
    }
    words
}

#[cfg(test)]
mod tests {
    use super::*;

    const SPOTIFY: &str = "[Desktop Entry]\nType=Application\nName=Spotify\nName[de]=Spotify DE\n\
        Icon=com.spotify.Client\nExec=env FOO=1 /usr/bin/spotify --uri=%U\nStartupWMClass=spotify\n\
        [Desktop Action New]\nName=Ignored\n";

    #[test]
    fn parses_main_group_only() {
        let parsed = parse_entry(SPOTIFY, &[]);
        assert_eq!(
            parsed,
            Some(ParsedEntry {
                name: "Spotify".into(),
                icon: "com.spotify.Client".into(),
                wm_class: Some("spotify".into()),
                exec_binary: Some("spotify".into()),
            })
        );
    }

    #[test]
    fn skips_non_applications_and_nameless_entries() {
        assert_eq!(
            parse_entry("[Desktop Entry]\nType=Link\nName=x\n", &[]),
            None
        );
        assert_eq!(
            parse_entry("[Desktop Entry]\nType=Application\n", &[]),
            None
        );
        assert_eq!(parse_entry("garbage\u{0}\n=\n[[", &[]), None);
    }

    #[test]
    fn exec_binary_ignores_wrappers() {
        assert_eq!(exec_binary("flatpak run org.x.Y"), None);
        assert_eq!(
            exec_binary("\"/opt/My App/app\" %U").as_deref(),
            Some("app")
        );
        assert_eq!(
            exec_binary("mpv --player-operation-mode=pseudo-gui -- %U").as_deref(),
            Some("mpv")
        );
        assert_eq!(exec_binary(""), None);
    }

    #[test]
    fn index_matches_by_binary_id_suffix_and_class() {
        let mut index = DesktopIndex::default();
        index.insert(
            "com.spotify.Client".into(),
            parse_entry(SPOTIFY, &[]).unwrap_or_else(|| unreachable!()),
        );

        for (id, binary) in [("", "spotify"), ("com.spotify.Client", ""), ("", "Client")] {
            let hints = AppHints {
                app_id: id.into(),
                binary: binary.into(),
                ..AppHints::default()
            };
            let found = index.lookup(&hints);
            assert_eq!(
                found.map(|f| f.id),
                Some("com.spotify.Client".to_owned()),
                "{id} {binary}"
            );
        }
        assert_eq!(
            index.lookup(&AppHints {
                binary: "nope".into(),
                ..AppHints::default()
            }),
            None
        );
    }

    #[test]
    fn locale_candidates_follow_the_spec_order() {
        assert_eq!(
            locale_candidates("de_DE.UTF-8@euro"),
            ["de_DE@euro", "de_DE", "de@euro", "de"]
        );
        assert_eq!(locale_candidates("pt_BR.UTF-8"), ["pt_BR", "pt"]);
        assert_eq!(locale_candidates("fr"), ["fr"]);
        assert_eq!(locale_candidates("C.UTF-8"), Vec::<String>::new());
        assert_eq!(locale_candidates(""), Vec::<String>::new());
        assert_eq!(locale_candidates("../../etc"), Vec::<String>::new());
    }

    #[test]
    fn the_most_specific_translation_wins() {
        let locales = locale_candidates("de_DE.UTF-8");
        let text = "[Desktop Entry]\nType=Application\nName=Files\nName[de]=Dateien\nName[de_DE]=Dateien DE\nName[fr]=Fichiers\n";
        assert_eq!(
            parse_entry(text, &locales).map(|e| e.name).as_deref(),
            Some("Dateien DE")
        );
        let text = "[Desktop Entry]\nName[fr]=Fichiers\nName=Files\n";
        assert_eq!(
            parse_entry(text, &locales).map(|e| e.name).as_deref(),
            Some("Files")
        );
    }

    #[test]
    fn icon_paths_are_not_passed_on_as_icon_names() {
        let mut index = DesktopIndex::default();
        let entry = parse_entry(
            "[Desktop Entry]\nName=App\nIcon=/opt/app/icon.png\nExec=app\n",
            &[],
        );
        index.insert("app".into(), entry.unwrap_or_else(|| unreachable!()));
        let found = index.lookup(&AppHints {
            binary: "app".into(),
            ..AppHints::default()
        });
        assert_eq!(found.map(|f| f.icon).as_deref(), Some(""));
    }

    #[test]
    fn desktop_id_flattens_subdirectories() {
        let id = desktop_id(
            Path::new("/usr/share/applications"),
            Path::new("/usr/share/applications/kde/foo.desktop"),
        );
        assert_eq!(id.as_deref(), Some("kde-foo"));
    }
}
