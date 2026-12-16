// SPDX-License-Identifier: Apache-2.0
//! Finds an app's icon file in the system icon themes.
//!
//! This is the part of the freedesktop icon theme rules that app icons need:
//! the user's theme first, then the themes it inherits from, then `hicolor`
//! (where apps install their own icon), then the old `pixmaps` folder. A
//! scalable icon wins; otherwise the smallest bitmap that is large enough.
//!
//! Icon names come from other programs through the engine, so they are
//! treated as untrusted: only plain names are looked up, never paths.

use std::collections::HashMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

const FALLBACK_THEME: &str = "hicolor";
const MAX_NAME: usize = 128;
const MAX_THEMES: usize = 16;
const MAX_CACHED: usize = 256;
const EXTENSIONS: [&str; 2] = ["svg", "png"];

/// Looks icons up and remembers the answers.
#[derive(Debug)]
pub struct IconFinder {
    /// Folders that hold icon themes, most important first.
    roots: Vec<PathBuf>,
    pixmaps: Vec<PathBuf>,
    /// Theme names to search, in order.
    themes: Vec<String>,
    /// The size the window draws icons at, in real pixels.
    size: u32,
    cache: HashMap<String, Option<PathBuf>>,
}

impl IconFinder {
    /// Uses the standard folders of this session.
    pub fn for_session(size: u32) -> Self {
        let home = env::var_os("HOME").map(PathBuf::from);
        let data_home = env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .filter(|path| path.is_absolute())
            .or_else(|| home.as_ref().map(|home| home.join(".local/share")));
        let data_dirs = env::var("XDG_DATA_DIRS")
            .ok()
            .filter(|dirs| !dirs.is_empty())
            .unwrap_or_else(|| "/usr/local/share:/usr/share".to_owned());

        let mut data: Vec<PathBuf> = data_home.into_iter().collect();
        data.extend(
            data_dirs
                .split(':')
                .map(PathBuf::from)
                .filter(|path| path.is_absolute()),
        );

        let mut roots: Vec<PathBuf> = home.iter().map(|home| home.join(".icons")).collect();
        roots.extend(data.iter().map(|dir| dir.join("icons")));
        let pixmaps = data.iter().map(|dir| dir.join("pixmaps")).collect();
        Self::new(roots, pixmaps, size)
    }

    pub fn new(roots: Vec<PathBuf>, pixmaps: Vec<PathBuf>, size: u32) -> Self {
        let mut finder = Self {
            roots,
            pixmaps,
            themes: Vec::new(),
            size,
            cache: HashMap::new(),
        };
        finder.set_theme("");
        finder
    }

    /// Chooses the user's icon theme. An empty or odd name means the default.
    pub fn set_theme(&mut self, theme: &str) {
        let mut themes = Vec::new();
        if is_plain_name(theme) {
            self.add_theme(theme, &mut themes);
        }
        if !themes.iter().any(|known| known == FALLBACK_THEME) {
            themes.push(FALLBACK_THEME.to_owned());
        }
        if themes != self.themes {
            self.themes = themes;
            self.cache.clear();
        }
    }

    /// Adds a theme and, after it, the themes it inherits from.
    fn add_theme(&self, theme: &str, themes: &mut Vec<String>) {
        if themes.len() >= MAX_THEMES || themes.iter().any(|known| known == theme) {
            return;
        }
        themes.push(theme.to_owned());
        for parent in self.inherited(theme) {
            self.add_theme(&parent, themes);
        }
    }

    /// The `Inherits=` line of a theme's `index.theme`.
    fn inherited(&self, theme: &str) -> Vec<String> {
        self.roots
            .iter()
            .filter_map(|root| fs::read_to_string(root.join(theme).join("index.theme")).ok())
            .find_map(|index| {
                index.lines().find_map(|line| {
                    line.strip_prefix("Inherits=").map(|parents| {
                        parents
                            .split(',')
                            .map(str::trim)
                            .filter(|parent| is_plain_name(parent))
                            .map(str::to_owned)
                            .collect()
                    })
                })
            })
            .unwrap_or_default()
    }

    /// The icon's file, or `None` when no theme has it.
    pub fn find(&mut self, name: &str) -> Option<PathBuf> {
        if !is_plain_name(name) {
            return None;
        }
        if let Some(known) = self.cache.get(name) {
            return known.clone();
        }
        let found = self.search(name).or_else(|| {
            // Some apps report their icon with different capitals.
            let lower = name.to_lowercase();
            (lower != name).then(|| self.search(&lower)).flatten()
        });
        if self.cache.len() >= MAX_CACHED {
            self.cache.clear();
        }
        self.cache.insert(name.to_owned(), found.clone());
        found
    }

    fn search(&self, name: &str) -> Option<PathBuf> {
        for theme in &self.themes {
            // min_by_key keeps the first of equals, so an earlier folder wins.
            let best = self
                .roots
                .iter()
                .flat_map(|root| candidates(&root.join(theme), name))
                .min_by_key(|(rank, _)| rank.order(self.size));
            if let Some((_, path)) = best.filter(|(rank, _)| rank.fits(self.size)) {
                return Some(path);
            }
        }
        self.pixmaps
            .iter()
            .flat_map(|dir| {
                EXTENSIONS
                    .iter()
                    .map(move |ext| dir.join(format!("{name}.{ext}")))
            })
            .find(|path| path.is_file())
    }
}

/// What kind of file a candidate is.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Rank {
    Scalable,
    /// A bitmap, by its size in pixels.
    Bitmap(u32),
}

impl Rank {
    /// Sorts candidates, best first: scalable, then the smallest bitmap that
    /// is large enough, then the largest of the ones that are too small.
    fn order(self, wanted: u32) -> (u8, u32) {
        match self {
            Rank::Scalable => (0, 0),
            Rank::Bitmap(pixels) if pixels >= wanted => (1, pixels),
            Rank::Bitmap(pixels) => (2, u32::MAX - pixels),
        }
    }

    /// Any icon is better than none, but prefer a theme further down the list
    /// over a bitmap too small to look sharp.
    fn fits(self, wanted: u32) -> bool {
        match self {
            Rank::Scalable => true,
            Rank::Bitmap(pixels) => pixels >= wanted.min(48),
        }
    }
}

/// Every file for `name` among the app icons of one theme folder.
///
/// Themes use `48x48/apps/`, `scalable/apps/`, `48x48@2x/apps/` or the other
/// way round, `apps/48/`.
fn candidates(theme_dir: &Path, name: &str) -> Vec<(Rank, PathBuf)> {
    let mut found = Vec::new();
    for first in subdirs(theme_dir) {
        let label = file_name(&first);
        let layouts: Vec<(String, PathBuf)> = if label == "apps" {
            subdirs(&first)
                .into_iter()
                .map(|size_dir| (file_name(&size_dir), size_dir))
                .collect()
        } else {
            vec![(label, first.join("apps"))]
        };

        for (size_label, dir) in layouts {
            let Some(rank) = rank_of(&size_label) else {
                continue;
            };
            for extension in EXTENSIONS {
                let path = dir.join(format!("{name}.{extension}"));
                if path.is_file() {
                    // An SVG in a sized folder still scales.
                    let rank = if extension == "svg" {
                        Rank::Scalable
                    } else {
                        rank
                    };
                    found.push((rank, path));
                }
            }
        }
    }
    found
}

/// `scalable`, `48x48`, `48x48@2x`, `48` and `48@2x` are sizes; `symbolic`
/// (one-colour icons) and everything else is not.
fn rank_of(size_label: &str) -> Option<Rank> {
    if size_label == "scalable" {
        return Some(Rank::Scalable);
    }
    let (size, scale) = match size_label.split_once('@') {
        Some((size, scale)) => (size, scale.strip_suffix('x')?.parse::<u32>().ok()?),
        None => (size_label, 1),
    };
    let pixels = size.split('x').next()?.parse::<u32>().ok()?;
    Some(Rank::Bitmap(pixels.checked_mul(scale)?))
}

fn subdirs(dir: &Path) -> Vec<PathBuf> {
    fs::read_dir(dir)
        .map(|entries| {
            entries
                .filter_map(Result::ok)
                .map(|entry| entry.path())
                .filter(|path| path.is_dir())
                .collect()
        })
        .unwrap_or_default()
}

fn file_name(path: &Path) -> String {
    path.file_name()
        .map(|name| name.to_string_lossy().into_owned())
        .unwrap_or_default()
}

/// True for a name that can only ever be one path component.
fn is_plain_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= MAX_NAME
        && !name.starts_with('.')
        && name
            .chars()
            .all(|c| c.is_alphanumeric() || matches!(c, '-' | '_' | '.' | '+'))
}

/// A `file://` URL for QML, with everything outside the safe set escaped.
pub fn file_url(path: &Path) -> String {
    const HEX: &[u8; 16] = b"0123456789ABCDEF";
    let mut url = String::from("file://");
    for &byte in path.as_os_str().as_encoded_bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'/' | b'-' | b'_' | b'.' | b'~' => {
                url.push(char::from(byte));
            }
            _ => {
                url.push('%');
                url.push(char::from(HEX[usize::from(byte >> 4)]));
                url.push(char::from(HEX[usize::from(byte & 0x0f)]));
            }
        }
    }
    url
}

#[cfg(test)]
mod tests {
    // A test that cannot set up its files should stop right there.
    #![allow(clippy::panic)]

    use super::*;

    /// A throw-away icon tree under the system's temporary folder.
    struct Tree(PathBuf);

    impl Tree {
        fn new(test: &str) -> Self {
            let dir = env::temp_dir().join(format!("soundmix-icons-{}-{test}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            Self(dir)
        }

        fn file(&self, path: &str, content: &str) -> PathBuf {
            let path = self.0.join(path);
            if let Some(parent) = path.parent() {
                fs::create_dir_all(parent).unwrap_or_else(|e| panic!("create {parent:?}: {e}"));
            }
            fs::write(&path, content).unwrap_or_else(|e| panic!("write {path:?}: {e}"));
            path
        }

        fn finder(&self, theme: &str) -> IconFinder {
            let mut finder = IconFinder::new(
                vec![self.0.join("home-icons"), self.0.join("icons")],
                vec![self.0.join("pixmaps")],
                96,
            );
            finder.set_theme(theme);
            finder
        }
    }

    impl Drop for Tree {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn an_app_icon_in_hicolor_is_found() {
        let tree = Tree::new("hicolor");
        let icon = tree.file("icons/hicolor/scalable/apps/firefox.svg", "<svg/>");
        assert_eq!(tree.finder("").find("firefox"), Some(icon));
    }

    #[test]
    fn the_users_theme_wins_over_hicolor() {
        let tree = Tree::new("theme-first");
        tree.file("icons/hicolor/scalable/apps/firefox.svg", "<svg/>");
        let themed = tree.file("icons/Yaru/48x48/apps/firefox.png", "png");
        assert_eq!(tree.finder("Yaru").find("firefox"), Some(themed));
    }

    #[test]
    fn inherited_themes_are_searched_before_hicolor() {
        let tree = Tree::new("inherits");
        tree.file(
            "icons/Mine/index.theme",
            "[Icon Theme]\nName=Mine\nInherits=Parent,hicolor\n",
        );
        tree.file("icons/hicolor/48x48/apps/mpv.png", "png");
        let parent = tree.file("icons/Parent/apps/64/mpv.svg", "<svg/>");
        assert_eq!(tree.finder("Mine").find("mpv"), Some(parent));
    }

    #[test]
    fn themes_that_inherit_each_other_do_not_loop() {
        let tree = Tree::new("loop");
        tree.file("icons/A/index.theme", "Inherits=B\n");
        tree.file("icons/B/index.theme", "Inherits=A\n");
        let icon = tree.file("icons/hicolor/scalable/apps/vlc.svg", "<svg/>");
        assert_eq!(tree.finder("A").find("vlc"), Some(icon));
    }

    #[test]
    fn scalable_beats_bitmaps_and_big_enough_beats_too_small() {
        let tree = Tree::new("sizes");
        tree.file("icons/hicolor/16x16/apps/app.png", "png");
        tree.file("icons/hicolor/256x256/apps/app.png", "png");
        let good = tree.file("icons/hicolor/48x48@2x/apps/app.png", "png");
        assert_eq!(
            tree.finder("").find("app"),
            Some(good.clone()),
            "smallest that is big enough"
        );

        let best = tree.file("icons/hicolor/scalable/apps/app.svg", "<svg/>");
        assert_eq!(tree.finder("").find("app"), Some(best));
    }

    #[test]
    fn a_tiny_themed_bitmap_loses_to_a_proper_icon_further_down() {
        let tree = Tree::new("tiny");
        tree.file("icons/Small/16x16/apps/app.png", "png");
        let proper = tree.file("icons/hicolor/scalable/apps/app.svg", "<svg/>");
        assert_eq!(tree.finder("Small").find("app"), Some(proper));
    }

    #[test]
    fn symbolic_icons_are_not_app_icons() {
        let tree = Tree::new("symbolic");
        tree.file("icons/hicolor/symbolic/apps/app-symbolic.svg", "<svg/>");
        assert_eq!(tree.finder("").find("app-symbolic"), None);
    }

    #[test]
    fn the_first_icon_folder_wins() {
        let tree = Tree::new("roots");
        tree.file("icons/hicolor/scalable/apps/app.svg", "<svg/>");
        let own = tree.file("home-icons/hicolor/scalable/apps/app.svg", "<svg/>");
        assert_eq!(tree.finder("").find("app"), Some(own));
    }

    #[test]
    fn pixmaps_are_the_last_resort() {
        let tree = Tree::new("pixmaps");
        let old = tree.file("pixmaps/oldapp.png", "png");
        assert_eq!(tree.finder("").find("oldapp"), Some(old));
    }

    #[test]
    fn capitals_do_not_matter_when_the_exact_name_is_missing() {
        let tree = Tree::new("case");
        let icon = tree.file("icons/hicolor/scalable/apps/spotify.svg", "<svg/>");
        assert_eq!(tree.finder("").find("Spotify"), Some(icon));
    }

    #[test]
    fn unknown_icons_are_none_and_stay_none() {
        let tree = Tree::new("missing");
        let mut finder = tree.finder("");
        assert_eq!(finder.find("nothing"), None);
        tree.file("icons/hicolor/scalable/apps/nothing.svg", "<svg/>");
        assert_eq!(finder.find("nothing"), None, "answers are remembered");
        finder.set_theme("");
        assert_eq!(finder.find("nothing"), None, "same themes, same answers");
    }

    #[test]
    fn changing_the_theme_forgets_old_answers() {
        let tree = Tree::new("retheme");
        let plain = tree.file("icons/hicolor/scalable/apps/app.svg", "<svg/>");
        let themed = tree.file("icons/Fancy/scalable/apps/app.svg", "<svg/>");
        let mut finder = tree.finder("");
        assert_eq!(finder.find("app"), Some(plain));
        finder.set_theme("Fancy");
        assert_eq!(finder.find("app"), Some(themed));
    }

    #[test]
    fn names_that_could_leave_the_icon_folders_are_refused() {
        let tree = Tree::new("paths");
        tree.file("secret.svg", "<svg/>");
        tree.file("icons/hicolor/scalable/apps/ok.svg", "<svg/>");
        let mut finder = tree.finder("");
        for name in [
            "../../../../secret",
            "/etc/passwd",
            "a/b",
            "..",
            ".hidden",
            "",
            "a\0b",
            "nul\u{0}",
            &"x".repeat(MAX_NAME + 1),
        ] {
            assert_eq!(finder.find(name), None, "{name:?}");
        }
        assert!(finder.find("ok").is_some());

        let mut odd_theme = tree.finder("../..");
        assert_eq!(odd_theme.themes, [FALLBACK_THEME]);
        assert!(odd_theme.find("ok").is_some());
    }

    #[test]
    fn size_folders_are_understood() {
        assert_eq!(rank_of("scalable"), Some(Rank::Scalable));
        assert_eq!(rank_of("48x48"), Some(Rank::Bitmap(48)));
        assert_eq!(rank_of("48x48@2x"), Some(Rank::Bitmap(96)));
        assert_eq!(rank_of("64"), Some(Rank::Bitmap(64)));
        assert_eq!(rank_of("symbolic"), None);
        assert_eq!(rank_of("apps"), None);
        assert_eq!(rank_of("4294967295x1@9x"), None, "no overflow");
    }

    #[test]
    fn file_urls_escape_what_a_url_cannot_hold() {
        assert_eq!(
            file_url(Path::new("/usr/share/a-b_c.svg")),
            "file:///usr/share/a-b_c.svg"
        );
        assert_eq!(
            file_url(Path::new("/tmp/My Icons/#1?.png")),
            "file:///tmp/My%20Icons/%231%3F.png"
        );
        assert_eq!(file_url(Path::new("/tmp/é.svg")), "file:///tmp/%C3%A9.svg");
    }
}
