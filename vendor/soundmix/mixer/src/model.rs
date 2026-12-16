// SPDX-License-Identifier: Apache-2.0
//! What the window shows: one channel per app, not one per audio stream.
//!
//! A browser playing in five tabs has five streams and is still one app. The
//! grouping, the app's combined volume and its combined level are worked out
//! here, so the QML side only draws.

use std::collections::{BTreeMap, HashMap, HashSet};

use serde_json::{Value, json};

pub const MAX_VOLUME: f64 = 1.5;
/// More streams than any desktop has; a limit so a misbehaving engine cannot
/// grow the window's memory without bound.
pub const MAX_STREAMS: usize = 256;
/// Id the engine uses for the output device in level reports.
pub const OUTPUT_ID: u32 = 0;

/// One audio stream, as the engine describes it.
#[derive(Debug, Clone, PartialEq)]
pub struct Stream {
    pub id: u32,
    /// What groups streams into one app.
    pub app_key: String,
    pub app_name: String,
    pub icon_name: String,
    pub title: String,
    /// 0 to 1.5; 1 is 100 %.
    pub volume: f64,
    pub muted: bool,
    /// Playing right now, as opposed to paused.
    pub active: bool,
}

/// Every stream of one app, seen as one channel.
#[derive(Debug, Clone, PartialEq)]
pub struct App {
    pub key: String,
    pub name: String,
    pub icon_name: String,
    /// The distinct titles of what is playing.
    pub titles: Vec<String>,
    /// The loudest stream's volume.
    pub volume: f64,
    /// True when every stream is muted.
    pub muted: bool,
    /// True when any stream is playing.
    pub active: bool,
    pub stream_ids: Vec<u32>,
}

impl App {
    /// The record the QML side reads. `icon` is a file URL, or empty when the
    /// icon theme has nothing for this app.
    pub fn to_json(&self, icon: &str) -> Value {
        json!({
            "key": self.key,
            "name": self.name,
            "icon": icon,
            "titles": self.titles,
            "volume": self.volume,
            "muted": self.muted,
            "active": self.active,
            "streams": self.stream_ids.len(),
        })
    }
}

/// The streams the engine has announced.
#[derive(Debug, Default)]
pub struct Streams(Vec<Stream>);

impl Streams {
    pub fn replace(&mut self, streams: impl IntoIterator<Item = Stream>) {
        self.0 = streams.into_iter().take(MAX_STREAMS).collect();
    }

    /// Adds a stream, or replaces the one with the same id.
    pub fn upsert(&mut self, stream: Stream) {
        match self.0.iter().position(|known| known.id == stream.id) {
            Some(index) => self.0[index] = stream,
            None if self.0.len() < MAX_STREAMS => self.0.push(stream),
            None => {}
        }
    }

    pub fn remove(&mut self, id: u32) {
        self.0.retain(|stream| stream.id != id);
    }

    pub fn clear(&mut self) {
        self.0.clear();
    }

    #[cfg(test)]
    pub fn len(&self) -> usize {
        self.0.len()
    }

    /// One entry per app, sorted by name so channels never swap places when an
    /// app pauses or a volume changes.
    pub fn apps(&self) -> Vec<App> {
        let mut groups: BTreeMap<&str, Vec<&Stream>> = BTreeMap::new();
        for stream in &self.0 {
            groups.entry(&stream.app_key).or_default().push(stream);
        }

        let mut apps: Vec<App> = groups
            .into_iter()
            .map(|(key, mut members)| {
                members.sort_by_key(|stream| stream.id);
                let playing: Vec<&Stream> = members.iter().copied().filter(|s| s.active).collect();
                // Describe the app by what is playing; fall back to everything.
                let shown = if playing.is_empty() {
                    &members
                } else {
                    &playing
                };
                let pick = |field: fn(&Stream) -> &str| {
                    shown
                        .iter()
                        .chain(members.iter())
                        .map(|stream| field(stream))
                        .find(|text| !text.is_empty())
                        .unwrap_or_default()
                        .to_owned()
                };

                let mut titles: Vec<String> = Vec::new();
                for stream in shown {
                    if !stream.title.is_empty() && !titles.contains(&stream.title) {
                        titles.push(stream.title.clone());
                    }
                }

                App {
                    key: key.to_owned(),
                    name: pick(|stream| &stream.app_name),
                    icon_name: pick(|stream| &stream.icon_name),
                    titles,
                    volume: members.iter().map(|s| s.volume).fold(0.0, f64::max),
                    muted: members.iter().all(|stream| stream.muted),
                    active: !playing.is_empty(),
                    stream_ids: members.iter().map(|stream| stream.id).collect(),
                }
            })
            .collect();

        apps.sort_by(|a, b| {
            a.name
                .to_lowercase()
                .cmp(&b.name.to_lowercase())
                .then_with(|| a.key.cmp(&b.key))
        });
        apps
    }
}

/// Remembers the last level of every stream and answers per app.
///
/// The engine only reports a stream while its level changes (a stream going
/// silent is sent once with 0 and then left out), so the last value is kept.
#[derive(Debug, Default)]
pub struct Levels(HashMap<u32, f64>);

impl Levels {
    /// Takes one report from the engine and returns what the window should
    /// redraw: the output's level if it was in the report, and the level of
    /// every app that had a stream in it.
    pub fn update(&mut self, pairs: &[(u32, f64)], apps: &[App]) -> Value {
        let mut seen = HashSet::new();
        for &(id, peak) in pairs.iter().take(MAX_STREAMS + 1) {
            if peak.is_finite() {
                self.0.insert(id, peak.clamp(0.0, 1.0));
                seen.insert(id);
            }
        }

        // Forget streams that are gone.
        let known: HashSet<u32> = apps
            .iter()
            .flat_map(|app| app.stream_ids.iter().copied())
            .chain([OUTPUT_ID])
            .collect();
        self.0.retain(|id, _| known.contains(id));

        let mut app_peaks = serde_json::Map::new();
        for app in apps {
            if app.stream_ids.iter().any(|id| seen.contains(id)) {
                let peak = app
                    .stream_ids
                    .iter()
                    .filter_map(|id| self.0.get(id))
                    .fold(0.0, |loudest: f64, &peak| loudest.max(peak));
                app_peaks.insert(app.key.clone(), json!(peak));
            }
        }

        let mut report = serde_json::Map::new();
        if seen.contains(&OUTPUT_ID) {
            report.insert("output".to_owned(), json!(self.0.get(&OUTPUT_ID)));
        }
        report.insert("apps".to_owned(), Value::Object(app_peaks));
        Value::Object(report)
    }

    pub fn clear(&mut self) {
        self.0.clear();
    }
}

/// Returns the volume if the engine would accept it.
pub fn valid_volume(volume: f64) -> Option<f64> {
    (volume.is_finite() && (0.0..=MAX_VOLUME).contains(&volume)).then_some(volume)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn stream(id: u32, app_key: &str) -> Stream {
        Stream {
            id,
            app_key: app_key.to_owned(),
            app_name: app_key.to_owned(),
            icon_name: app_key.to_owned(),
            title: String::new(),
            volume: 0.5,
            muted: false,
            active: true,
        }
    }

    fn streams(list: Vec<Stream>) -> Streams {
        let mut streams = Streams::default();
        streams.replace(list);
        streams
    }

    #[test]
    fn volumes_outside_the_contract_are_refused() {
        assert_eq!(valid_volume(0.0), Some(0.0));
        assert_eq!(valid_volume(1.5), Some(1.5));
        assert_eq!(valid_volume(1.51), None);
        assert_eq!(valid_volume(-0.1), None);
        assert_eq!(valid_volume(f64::NAN), None);
        assert_eq!(valid_volume(f64::INFINITY), None);
    }

    #[test]
    fn streams_of_one_app_become_one_channel() {
        let apps = streams(vec![
            Stream {
                title: "Video B".into(),
                volume: 0.3,
                ..stream(7, "firefox")
            },
            Stream {
                title: "Video A".into(),
                volume: 0.8,
                muted: true,
                ..stream(3, "firefox")
            },
            Stream {
                title: "film.mkv".into(),
                ..stream(5, "mpv")
            },
        ])
        .apps();

        assert_eq!(apps.len(), 2);
        let firefox = &apps[0];
        assert_eq!(firefox.key, "firefox");
        assert_eq!(firefox.stream_ids, [3, 7]);
        assert_eq!(firefox.volume, 0.8, "the loudest stream");
        assert!(!firefox.muted, "only muted when every stream is");
        assert_eq!(firefox.titles, ["Video A", "Video B"]);
        assert_eq!(apps[1].key, "mpv");
    }

    #[test]
    fn an_app_is_muted_when_all_of_its_streams_are() {
        let apps = streams(vec![
            Stream {
                muted: true,
                ..stream(1, "firefox")
            },
            Stream {
                muted: true,
                ..stream(2, "firefox")
            },
        ])
        .apps();
        assert!(apps[0].muted);
    }

    #[test]
    fn a_shared_title_is_listed_once() {
        let apps = streams(vec![
            Stream {
                title: "Song".into(),
                ..stream(1, "spotify")
            },
            Stream {
                title: "Song".into(),
                ..stream(2, "spotify")
            },
        ])
        .apps();
        assert_eq!(apps[0].titles, ["Song"]);
    }

    #[test]
    fn a_playing_stream_describes_the_app() {
        let apps = streams(vec![
            Stream {
                active: false,
                title: "Paused film".into(),
                app_name: String::new(),
                icon_name: String::new(),
                ..stream(1, "vlc")
            },
            Stream {
                title: "Playing film".into(),
                app_name: "VLC".into(),
                icon_name: "vlc-icon".into(),
                ..stream(2, "vlc")
            },
        ])
        .apps();
        let vlc = &apps[0];
        assert!(vlc.active);
        assert_eq!(vlc.name, "VLC");
        assert_eq!(vlc.icon_name, "vlc-icon");
        assert_eq!(vlc.titles, ["Playing film"]);
    }

    #[test]
    fn a_paused_app_is_described_by_its_paused_streams() {
        let apps = streams(vec![Stream {
            active: false,
            title: "Paused film".into(),
            ..stream(1, "vlc")
        }])
        .apps();
        assert!(!apps[0].active);
        assert_eq!(apps[0].titles, ["Paused film"]);
    }

    #[test]
    fn missing_names_come_from_any_stream_that_has_one() {
        let apps = streams(vec![
            Stream {
                app_name: String::new(),
                icon_name: String::new(),
                ..stream(1, "game")
            },
            Stream {
                app_name: "Game".into(),
                icon_name: "game-icon".into(),
                active: false,
                ..stream(2, "game")
            },
        ])
        .apps();
        assert_eq!(apps[0].name, "Game");
        assert_eq!(apps[0].icon_name, "game-icon");
    }

    #[test]
    fn channels_are_sorted_by_name_whatever_plays() {
        let apps = streams(vec![
            Stream {
                app_name: "zoom".into(),
                ..stream(1, "z")
            },
            Stream {
                app_name: "Audacity".into(),
                active: false,
                ..stream(2, "a")
            },
            Stream {
                app_name: "mpv".into(),
                ..stream(3, "m")
            },
        ])
        .apps();
        let names: Vec<&str> = apps.iter().map(|app| app.name.as_str()).collect();
        assert_eq!(names, ["Audacity", "mpv", "zoom"]);
    }

    #[test]
    fn the_list_upserts_in_place_and_removes() {
        let mut list = Streams::default();
        list.upsert(stream(7, "firefox"));
        list.upsert(stream(8, "mpv"));
        list.upsert(Stream {
            volume: 0.25,
            ..stream(7, "firefox")
        });
        assert_eq!(list.len(), 2);
        assert_eq!(list.apps()[0].volume, 0.25);
        list.remove(7);
        assert_eq!(list.apps().len(), 1);
        list.clear();
        assert_eq!(list.len(), 0);
    }

    #[test]
    fn the_list_is_capped() {
        let mut list = Streams::default();
        let many = u32::try_from(MAX_STREAMS + 50).unwrap_or(u32::MAX);
        for id in 0..many {
            list.upsert(stream(id, "app"));
        }
        assert_eq!(list.len(), MAX_STREAMS);
        list.replace((0..many).map(|id| stream(id, "app")));
        assert_eq!(list.len(), MAX_STREAMS);
    }

    #[test]
    fn the_record_for_the_window_has_what_it_draws() {
        let apps = streams(vec![
            Stream {
                title: "A".into(),
                ..stream(1, "firefox")
            },
            Stream {
                title: "B".into(),
                ..stream(2, "firefox")
            },
        ])
        .apps();
        assert_eq!(
            apps[0].to_json("file:///icon.svg"),
            json!({
                "key": "firefox", "name": "firefox", "icon": "file:///icon.svg",
                "titles": ["A", "B"], "volume": 0.5, "muted": false, "active": true,
                "streams": 2,
            })
        );
    }

    #[test]
    fn an_app_is_as_loud_as_its_loudest_stream() {
        let apps = streams(vec![
            stream(1, "firefox"),
            stream(2, "firefox"),
            stream(3, "mpv"),
        ])
        .apps();
        let mut levels = Levels::default();
        let report = levels.update(&[(1, 0.2), (2, 0.7), (OUTPUT_ID, 0.5)], &apps);
        assert_eq!(report, json!({"output": 0.5, "apps": {"firefox": 0.7}}));
    }

    #[test]
    fn a_stream_left_out_of_a_report_keeps_its_level() {
        let apps = streams(vec![stream(1, "firefox"), stream(2, "firefox")]).apps();
        let mut levels = Levels::default();
        levels.update(&[(1, 0.6), (2, 0.9)], &apps);
        let report = levels.update(&[(2, 0.1)], &apps);
        assert_eq!(report, json!({"apps": {"firefox": 0.6}}));
    }

    #[test]
    fn levels_are_clamped_and_nonsense_is_dropped() {
        let apps = streams(vec![stream(3, "a"), stream(4, "b"), stream(5, "c")]).apps();
        let mut levels = Levels::default();
        let report = levels.update(&[(3, 7.0), (4, f64::NAN), (5, -1.0), (99, 0.5)], &apps);
        assert_eq!(report, json!({"apps": {"a": 1.0, "c": 0.0}}));
    }

    #[test]
    fn levels_of_streams_that_left_are_forgotten() {
        let mut list = streams(vec![stream(1, "firefox"), stream(2, "firefox")]);
        let mut levels = Levels::default();
        levels.update(&[(1, 0.9), (2, 0.1)], &list.apps());
        list.remove(1);
        let report = levels.update(&[(2, 0.1)], &list.apps());
        assert_eq!(report, json!({"apps": {"firefox": 0.1}}));
    }
}
