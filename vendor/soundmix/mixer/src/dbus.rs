// SPDX-License-Identifier: Apache-2.0
//! The D-Bus side of the mixer window: a client of the SoundMix engine.
//!
//! The contract is `data/dbus/io.github.djshiye.SoundMix.Mixer1.xml`.
//!
//! Nothing received from the bus is trusted: lists are size-capped, only
//! known keys with the expected types are kept, text is cut to a sane length
//! and numbers are range-checked before they reach the interface.

use std::collections::HashMap;
use std::sync::mpsc::Receiver;
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread;

use futures_lite::StreamExt;
use serde_json::{Value, json};
use zbus::{Connection, OwnedVariant, Proxy, Variant, fdo};

use crate::icons::{self, IconFinder};
use crate::model::{Levels, MAX_STREAMS, MAX_VOLUME, Stream, Streams};

const BUS_NAME: &str = "io.github.djshiye.SoundMix";
const OBJECT_PATH: &str = "/io/github/djshiye/SoundMix";
const INTERFACE: &str = "io.github.djshiye.SoundMix.Mixer1";
const API_VERSION: u32 = 1;

const MAX_TEXT: usize = 512;
/// Icons are drawn at 48 points; this covers a 2x display.
const ICON_PIXELS: u32 = 96;

/// A request from the window.
#[derive(Debug, Clone, PartialEq)]
pub enum Command {
    SetAppVolume(String, f64),
    SetAppMute(String, bool),
    SetOutputVolume(f64),
    SetOutputMute(bool),
    WatchLevels(bool),
    Retry,
}

/// Something the window should show.
#[derive(Debug, Clone, PartialEq)]
pub enum Update {
    /// `connecting`, `connected`, `missing` or `outdated`.
    State(&'static str),
    /// JSON array with one record per app.
    Apps(String),
    /// JSON object for the output device; empty when there is none.
    Output(String),
    /// JSON object with the levels to redraw.
    Levels(String),
}

type Record = HashMap<String, OwnedVariant>;

fn text(record: &Record, key: &str) -> String {
    match record.get(key).map(|value| &**value) {
        Some(Variant::Str(text)) => text.as_str().chars().take(MAX_TEXT).collect(),
        _ => String::new(),
    }
}

fn volume(record: &Record, key: &str) -> Option<f64> {
    match record.get(key).map(|value| &**value) {
        Some(Variant::F64(volume)) if volume.is_finite() => Some(volume.clamp(0.0, MAX_VOLUME)),
        _ => None,
    }
}

fn flag(record: &Record, key: &str) -> Option<bool> {
    match record.get(key).map(|value| &**value) {
        Some(Variant::Bool(flag)) => Some(*flag),
        _ => None,
    }
}

/// Reads a stream record. `None` when it has no usable id.
pub fn stream_from_record(record: &Record) -> Option<Stream> {
    let id = match record.get("id").map(|value| &**value) {
        Some(Variant::U32(id)) => *id,
        _ => return None,
    };
    let app_name = text(record, "app_name");
    let app_key = Some(text(record, "app_key"))
        .filter(|key| !key.is_empty())
        .unwrap_or_else(|| app_name.to_lowercase());
    Some(Stream {
        id,
        app_key,
        app_name,
        icon_name: text(record, "icon_name"),
        title: text(record, "title"),
        volume: volume(record, "volume").unwrap_or(0.0),
        muted: flag(record, "muted").unwrap_or(false),
        active: flag(record, "active").unwrap_or(true),
    })
}

/// Reads an output record. Empty when the engine has no output device.
pub fn output_to_json(record: &Record) -> String {
    let Some(volume) = volume(record, "volume") else {
        return String::new();
    };
    let description = Some(text(record, "description"))
        .filter(|description| !description.is_empty())
        .unwrap_or_else(|| text(record, "name"));
    json!({
        "description": description,
        "volume": volume,
        "muted": flag(record, "muted").unwrap_or(false),
    })
    .to_string()
}

#[derive(Debug)]
struct Shared {
    streams: Streams,
    levels: Levels,
    icons: IconFinder,
    want_levels: bool,
}

#[derive(Clone)]
struct Client<F> {
    proxy: Proxy<'static>,
    shared: Arc<Mutex<Shared>>,
    notify: F,
}

impl<F: Fn(Update) + Send + Clone + 'static> Client<F> {
    fn shared(&self) -> MutexGuard<'_, Shared> {
        // The data is plain; a panic elsewhere cannot leave it half-updated.
        self.shared
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    fn publish_apps(&self) {
        let json = {
            let mut shared = self.shared();
            let apps = shared.streams.apps();
            let records: Vec<Value> = apps
                .iter()
                .map(|app| {
                    let icon = shared
                        .icons
                        .find(&app.icon_name)
                        .map(|path| icons::file_url(&path))
                        .unwrap_or_default();
                    app.to_json(&icon)
                })
                .collect();
            Value::Array(records).to_string()
        };
        (self.notify)(Update::Apps(json));
    }

    fn disconnected(&self, state: &'static str) {
        {
            let mut shared = self.shared();
            shared.streams.clear();
            shared.levels.clear();
        }
        (self.notify)(Update::State(state));
        self.publish_apps();
        (self.notify)(Update::Output(String::new()));
    }

    /// Asks the desktop which icon theme the user has chosen. Desktops
    /// without the settings portal simply keep the default theme.
    async fn load_icon_theme(&self) {
        let reply: zbus::Result<OwnedVariant> = self
            .proxy
            .connection()
            .call_method(
                Some("org.freedesktop.portal.Desktop"),
                "/org/freedesktop/portal/desktop",
                Some("org.freedesktop.portal.Settings"),
                "ReadOne",
                &("org.gnome.desktop.interface", "icon-theme"),
            )
            .await
            .and_then(|reply| reply.body().deserialize());
        if let Ok(value) = reply
            && let Variant::Str(theme) = &*value
        {
            self.shared().icons.set_theme(theme.as_str());
        }
    }

    /// Loads everything from an engine that is on the bus.
    async fn sync(&self) {
        match self.proxy.get_property::<u32>("ApiVersion").await {
            Ok(API_VERSION) => {}
            Ok(_) => return self.disconnected("outdated"),
            Err(_) => return self.disconnected("missing"),
        }

        let records: Vec<Record> = match self.proxy.call("GetStreams", &()).await {
            Ok(records) => records,
            Err(_) => return self.disconnected("missing"),
        };
        self.shared().streams.replace(
            records
                .iter()
                .take(MAX_STREAMS)
                .filter_map(stream_from_record),
        );
        self.publish_apps();

        let output = match self.proxy.call::<_, _, Record>("GetOutput", &()).await {
            Ok(record) => output_to_json(&record),
            Err(_) => String::new(),
        };
        (self.notify)(Update::Output(output));

        if self.shared().want_levels {
            let _ = self.proxy.call::<_, _, ()>("WatchLevels", &(true,)).await;
        }
        (self.notify)(Update::State("connected"));
    }

    /// Starts the engine if D-Bus knows how to, then syncs.
    async fn connect(&self) {
        (self.notify)(Update::State("connecting"));
        self.load_icon_theme().await;
        if let Ok(bus) = fdo::DBusProxy::new(self.proxy.connection()).await
            && let Ok(name) = BUS_NAME.try_into()
        {
            let _ = bus.start_service_by_name(name, 0).await;
        }
        self.sync().await;
    }

    async fn run(&self, command: Command) {
        let result: zbus::Result<()> = match &command {
            Command::SetAppVolume(key, volume) => {
                self.proxy.call("SetAppVolume", &(key, volume)).await
            }
            Command::SetAppMute(key, muted) => self.proxy.call("SetAppMute", &(key, muted)).await,
            Command::SetOutputVolume(volume) => {
                self.proxy.call("SetOutputVolume", &(volume,)).await
            }
            Command::SetOutputMute(muted) => self.proxy.call("SetOutputMute", &(muted,)).await,
            Command::WatchLevels(enable) => {
                let changed = std::mem::replace(&mut self.shared().want_levels, *enable) != *enable;
                if !changed {
                    return;
                }
                // Meters are optional: an engine without them answers with an error.
                let _ = self.proxy.call::<_, _, ()>("WatchLevels", &(enable,)).await;
                return;
            }
            Command::Retry => return self.connect().await,
        };
        if let Err(error) = result {
            eprintln!("soundmix-mixer: {command:?} failed: {error}");
        }
    }

    /// Applies the engine's signals until the bus connection ends.
    async fn follow_signals(&self) -> zbus::Result<()> {
        let mut signals = self.proxy.receive_all_signals().await?;
        while let Some(message) = signals.next().await {
            let header = message.header();
            let Some(member) = header.member() else {
                continue;
            };
            let body = message.body();
            match member.as_str() {
                "StreamAdded" | "StreamChanged" => {
                    if let Ok((record,)) = body.deserialize::<(Record,)>()
                        && let Some(stream) = stream_from_record(&record)
                    {
                        self.shared().streams.upsert(stream);
                        self.publish_apps();
                    }
                }
                "StreamRemoved" => {
                    if let Ok((id,)) = body.deserialize::<(u32,)>() {
                        self.shared().streams.remove(id);
                        self.publish_apps();
                    }
                }
                "OutputChanged" => {
                    if let Ok((record,)) = body.deserialize::<(Record,)>() {
                        (self.notify)(Update::Output(output_to_json(&record)));
                    }
                }
                "Levels" => {
                    if let Ok((peaks,)) = body.deserialize::<(Vec<(u32, f64)>,)>() {
                        let report = {
                            let mut shared = self.shared();
                            let apps = shared.streams.apps();
                            shared.levels.update(&peaks, &apps)
                        };
                        (self.notify)(Update::Levels(report.to_string()));
                    }
                }
                _ => {}
            }
        }
        Ok(())
    }

    /// Re-syncs whenever the engine appears and clears when it leaves.
    async fn follow_owner(&self) -> zbus::Result<()> {
        let mut changes = self.proxy.receive_owner_changed().await?;
        while let Some(owner) = changes.next().await {
            match owner {
                Some(_) => self.sync().await,
                None => self.disconnected("missing"),
            }
        }
        Ok(())
    }
}

async fn open_proxy() -> zbus::Result<Proxy<'static>> {
    let connection = Connection::session().await?;
    zbus::proxy::Builder::<Proxy<'static>>::new(&connection)
        .destination(BUS_NAME)
        .path(OBJECT_PATH)
        .interface(INTERFACE)
        // The API version must be read fresh after every engine restart.
        .cache_properties(zbus::proxy::CacheProperties::No)
        .build()
        .await
}

/// Starts the worker threads. `notify` is called from them with every update.
pub fn spawn<F>(commands: Receiver<Command>, notify: F)
where
    F: Fn(Update) + Send + Clone + 'static,
{
    thread::spawn(move || {
        let proxy = match zbus::block_on(open_proxy()) {
            Ok(proxy) => proxy,
            Err(error) => {
                eprintln!("soundmix-mixer: no session bus: {error}");
                notify(Update::State("missing"));
                return;
            }
        };
        let client = Client {
            proxy,
            shared: Arc::new(Mutex::new(Shared {
                streams: Streams::default(),
                levels: Levels::default(),
                icons: IconFinder::for_session(ICON_PIXELS),
                want_levels: false,
            })),
            notify,
        };

        let signals = client.clone();
        thread::spawn(move || {
            if let Err(error) = zbus::block_on(signals.follow_signals()) {
                eprintln!("soundmix-mixer: lost the engine's signals: {error}");
            }
        });

        let owner = client.clone();
        thread::spawn(move || {
            if let Err(error) = zbus::block_on(owner.follow_owner()) {
                eprintln!("soundmix-mixer: lost track of the engine: {error}");
            }
        });

        zbus::block_on(client.connect());
        // Ends when the window, and with it the sender, is gone.
        for command in commands {
            zbus::block_on(client.run(command));
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse(json: &str) -> serde_json::Map<String, Value> {
        serde_json::from_str(json).unwrap_or_default()
    }

    fn record(entries: Vec<(&str, Variant<'static>)>) -> Record {
        entries
            .into_iter()
            .filter_map(|(key, value)| Some((key.to_owned(), OwnedVariant::try_from(value).ok()?)))
            .collect()
    }

    #[test]
    fn a_full_stream_record_is_read() {
        let stream = stream_from_record(&record(vec![
            ("id", Variant::U32(7)),
            ("app_key", Variant::from("org.mozilla.firefox")),
            ("app_name", Variant::from("Firefox")),
            ("icon_name", Variant::from("firefox")),
            ("title", Variant::from("A video")),
            ("volume", Variant::F64(0.4)),
            ("muted", Variant::Bool(true)),
            ("active", Variant::Bool(false)),
            ("pid", Variant::U32(1234)),
            ("surprise", Variant::from("ignored")),
        ]));
        assert_eq!(
            stream,
            Some(Stream {
                id: 7,
                app_key: "org.mozilla.firefox".into(),
                app_name: "Firefox".into(),
                icon_name: "firefox".into(),
                title: "A video".into(),
                volume: 0.4,
                muted: true,
                active: false,
            })
        );
    }

    #[test]
    fn a_stream_without_an_id_is_dropped() {
        assert_eq!(
            stream_from_record(&record(vec![("app_name", Variant::from("x"))])),
            None
        );
        assert_eq!(
            stream_from_record(&record(vec![("id", Variant::from("7"))])),
            None
        );
    }

    #[test]
    fn wrong_types_fall_back_to_safe_defaults() {
        let stream = stream_from_record(&record(vec![
            ("id", Variant::U32(1)),
            ("app_name", Variant::U32(5)),
            ("volume", Variant::from("loud")),
            ("muted", Variant::U32(1)),
            ("active", Variant::from("yes")),
        ]));
        assert_eq!(
            stream,
            Some(Stream {
                id: 1,
                app_key: String::new(),
                app_name: String::new(),
                icon_name: String::new(),
                title: String::new(),
                volume: 0.0,
                muted: false,
                active: true,
            })
        );
    }

    #[test]
    fn volumes_are_clamped_and_nonsense_becomes_silence() {
        let read = |volume: f64| {
            stream_from_record(&record(vec![
                ("id", Variant::U32(1)),
                ("volume", Variant::F64(volume)),
            ]))
            .map(|stream| stream.volume)
        };
        assert_eq!(read(9.0), Some(MAX_VOLUME));
        assert_eq!(read(-2.0), Some(0.0));
        assert_eq!(read(f64::NAN), Some(0.0));
        assert_eq!(read(f64::INFINITY), Some(0.0));
    }

    #[test]
    fn long_text_is_cut() {
        let stream = stream_from_record(&record(vec![
            ("id", Variant::U32(1)),
            ("title", Variant::from("x".repeat(10_000))),
        ]));
        assert_eq!(stream.map(|stream| stream.title.len()), Some(MAX_TEXT));
    }

    #[test]
    fn a_stream_without_an_app_key_is_grouped_by_its_name() {
        let stream = stream_from_record(&record(vec![
            ("id", Variant::U32(1)),
            ("app_name", Variant::from("Firefox")),
        ]));
        assert_eq!(
            stream.map(|stream| stream.app_key),
            Some("firefox".to_owned())
        );
    }

    #[test]
    fn the_output_record_is_read() {
        let json = output_to_json(&record(vec![
            ("name", Variant::from("alsa_output.pci")),
            ("description", Variant::from("Headphones")),
            ("volume", Variant::F64(3.0)),
            ("muted", Variant::Bool(true)),
            ("default", Variant::Bool(true)),
        ]));
        let output = parse(&json);
        assert_eq!(output["description"], "Headphones");
        assert_eq!(output["volume"], MAX_VOLUME);
        assert_eq!(output["muted"], true);
        assert_eq!(output.len(), 3);
    }

    #[test]
    fn an_output_without_a_description_uses_its_name() {
        let json = output_to_json(&record(vec![
            ("name", Variant::from("alsa_output.pci")),
            ("volume", Variant::F64(0.5)),
        ]));
        assert_eq!(parse(&json)["description"], "alsa_output.pci");
    }

    #[test]
    fn no_output_device_is_an_empty_answer() {
        assert_eq!(output_to_json(&record(vec![])), "");
        assert_eq!(
            output_to_json(&record(vec![("volume", Variant::from("x"))])),
            ""
        );
    }
}
