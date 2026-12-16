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

use futures_lite::{StreamExt, future};
use serde_json::{Value, json};
use zbus::proxy::MethodFlags;
use zbus::{Connection, OwnedVariant, Proxy, Variant, fdo};

use crate::icons::{self, IconFinder};
use crate::model::{App, Levels, MAX_STREAMS, MAX_VOLUME, Stream, Streams};

const BUS_NAME: &str = "io.github.djshiye.SoundMix";
const OBJECT_PATH: &str = "/io/github/djshiye/SoundMix";
const INTERFACE: &str = "io.github.djshiye.SoundMix.Mixer1";
const API_VERSION: u32 = 1;

const MAX_TEXT: usize = 512;
/// Signals handled in one go before the app list is sent to the window.
const MAX_BATCH: usize = 256;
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

/// A change the engine announced while a snapshot was being read.
#[derive(Debug, Clone)]
enum Change {
    Upsert(Stream),
    Remove(u32),
}

#[derive(Debug)]
struct Shared {
    streams: Streams,
    /// `streams.apps()`, kept until the streams change: level reports come
    /// thirty times a second and only need the grouping.
    apps: Option<Vec<App>>,
    levels: Levels,
    icons: IconFinder,
    want_levels: bool,
    /// Changes heard while `GetStreams` was on its way, if it is.
    journal: Option<Vec<Change>>,
    /// The app list the window has, so an unchanged one is not sent again.
    published: Option<String>,
}

impl Shared {
    fn new(icons: IconFinder) -> Self {
        Self {
            streams: Streams::default(),
            apps: None,
            levels: Levels::default(),
            icons,
            want_levels: false,
            journal: None,
            published: None,
        }
    }

    fn apps(&mut self) -> &[App] {
        let streams = &self.streams;
        self.apps.get_or_insert_with(|| streams.apps())
    }

    fn apply(&mut self, change: Change) {
        if let Some(journal) = &mut self.journal {
            journal.push(change.clone());
        }
        match change {
            Change::Upsert(stream) => self.streams.upsert(stream),
            Change::Remove(id) => self.streams.remove(id),
        }
        self.apps = None;
    }

    /// Takes a snapshot, then re-applies everything heard while it was
    /// being read. D-Bus delivers a reply and the signals around it from
    /// different queues, so their order is not known: a removal is final
    /// either way, and an update older than the snapshot is corrected by the
    /// engine's next one.
    fn replace(&mut self, snapshot: impl IntoIterator<Item = Stream>) {
        self.streams.replace(snapshot);
        for change in self.journal.take().unwrap_or_default() {
            match change {
                Change::Upsert(stream) => self.streams.upsert(stream),
                Change::Remove(id) => self.streams.remove(id),
            }
        }
        self.apps = None;
    }

    fn clear(&mut self) {
        self.streams.clear();
        self.apps = None;
        self.levels.clear();
        self.journal = None;
    }
}

#[derive(Clone)]
struct Client<F> {
    proxy: Proxy<'static>,
    shared: Arc<Mutex<Shared>>,
    /// One sync at a time: the window starting and the engine appearing can
    /// both ask for one.
    syncing: Arc<Mutex<()>>,
    notify: F,
}

impl<F: Fn(Update) + Send + Clone + 'static> Client<F> {
    fn shared(&self) -> MutexGuard<'_, Shared> {
        // The data is plain; a panic elsewhere cannot leave it half-updated.
        self.shared
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    /// Sends the app list to the window if it changed. The list is sent
    /// while the lock is held: three threads publish, and the window must
    /// get their lists in the order they were made.
    fn publish_apps(&self) {
        let mut shared = self.shared();
        let apps = shared.apps().to_vec();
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
        let json = Value::Array(records).to_string();
        if shared.published.as_ref() != Some(&json) {
            shared.published = Some(json.clone());
            (self.notify)(Update::Apps(json));
        }
    }

    fn disconnected(&self, state: &'static str) {
        self.shared().clear();
        (self.notify)(Update::State(state));
        self.publish_apps();
        (self.notify)(Update::Output(String::new()));
    }

    /// Calls the engine without starting it: a window that is only being
    /// tidy (it stops watching levels when the engine leaves) must not bring
    /// back an engine the user stopped. Starting it is `connect`'s job.
    async fn call<B>(&self, method: &'static str, body: &B) -> zbus::Result<()>
    where
        B: zbus::export::serde::ser::Serialize + zbus::DynamicType,
    {
        self.proxy
            .call_with_flags::<_, _, ()>(method, MethodFlags::NO_AUTO_START, body)
            .await
            .map(drop)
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
    // The lock is held across the calls on purpose. Each caller runs its
    // own executor on its own thread (`zbus::block_on`), so a second sync
    // simply waits for the first; nothing else on that thread is blocked.
    #[allow(clippy::await_holding_lock)]
    async fn sync(&self) {
        let syncing = Arc::clone(&self.syncing);
        let _one_at_a_time = syncing
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        match self.proxy.get_property::<u32>("ApiVersion").await {
            Ok(API_VERSION) => {}
            Ok(_) => return self.disconnected("outdated"),
            Err(_) => return self.disconnected("missing"),
        }

        self.shared().journal = Some(Vec::new());
        let records: Vec<Record> = match self.proxy.call("GetStreams", &()).await {
            Ok(records) => records,
            Err(_) => return self.disconnected("missing"),
        };
        self.shared().replace(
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
            let _ = self.call("WatchLevels", &(true,)).await;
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
            Command::SetAppVolume(key, volume) => self.call("SetAppVolume", &(key, volume)).await,
            Command::SetAppMute(key, muted) => self.call("SetAppMute", &(key, muted)).await,
            Command::SetOutputVolume(volume) => self.call("SetOutputVolume", &(volume,)).await,
            Command::SetOutputMute(muted) => self.call("SetOutputMute", &(muted,)).await,
            Command::WatchLevels(enable) => {
                let changed = {
                    let mut shared = self.shared();
                    let changed = std::mem::replace(&mut shared.want_levels, *enable) != *enable;
                    // The engine does not repeat a level that has not changed,
                    // so levels from before a pause would stay up for ever.
                    shared.levels.clear();
                    changed
                };
                if !changed {
                    return;
                }
                // Meters are optional: an engine without them answers with an error.
                let _ = self.call("WatchLevels", &(enable,)).await;
                return;
            }
            Command::Retry => return self.connect().await,
        };
        if let Err(error) = result {
            eprintln!("soundmix-mixer: {command:?} failed: {error}");
        }
    }

    /// Applies the engine's signals until the bus connection ends. A volume
    /// step changes every stream of an app, one signal each: all signals
    /// that are already waiting are applied before the window hears of it.
    async fn follow_signals(&self) -> zbus::Result<()> {
        let mut signals = self.proxy.receive_all_signals().await?;
        while let Some(message) = signals.next().await {
            let mut apps_changed = self.apply_signal(&message);
            for _ in 1..MAX_BATCH {
                match future::poll_once(signals.next()).await {
                    Some(Some(message)) => apps_changed |= self.apply_signal(&message),
                    Some(None) | None => break,
                }
            }
            if apps_changed {
                self.publish_apps();
            }
        }
        Ok(())
    }

    /// Applies one signal. Returns whether the app list changed.
    fn apply_signal(&self, message: &zbus::Message) -> bool {
        let header = message.header();
        let Some(member) = header.member() else {
            return false;
        };
        let body = message.body();
        match member.as_str() {
            "StreamAdded" | "StreamChanged" => {
                if let Ok((record,)) = body.deserialize::<(Record,)>()
                    && let Some(stream) = stream_from_record(&record)
                {
                    self.shared().apply(Change::Upsert(stream));
                    return true;
                }
            }
            "StreamRemoved" => {
                if let Ok((id,)) = body.deserialize::<(u32,)>() {
                    self.shared().apply(Change::Remove(id));
                    return true;
                }
            }
            "OutputChanged" => {
                if let Ok((record,)) = body.deserialize::<(Record,)>() {
                    (self.notify)(Update::Output(output_to_json(&record)));
                }
            }
            "Levels" => {
                if let Ok((peaks,)) = body.deserialize::<(Vec<(u32, f64)>,)>() {
                    let mut shared = self.shared();
                    // Levels that come after the window stopped asking are
                    // old news, and would linger once it asks again.
                    if !shared.want_levels {
                        return false;
                    }
                    let shared = &mut *shared;
                    let streams = &shared.streams;
                    let apps = shared.apps.get_or_insert_with(|| streams.apps());
                    let report = shared.levels.update(&peaks, apps);
                    (self.notify)(Update::Levels(report.to_string()));
                }
            }
            _ => {}
        }
        false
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

/// Drops every volume command that a later one for the same fader replaces.
/// Everything else keeps its order.
fn coalesce(commands: &[Command]) -> Vec<Command> {
    let superseded = |index: usize, command: &Command| {
        commands[index + 1..]
            .iter()
            .any(|later| match (command, later) {
                (Command::SetAppVolume(key, _), Command::SetAppVolume(later_key, _)) => {
                    key == later_key
                }
                (Command::SetOutputVolume(_), Command::SetOutputVolume(_)) => true,
                _ => false,
            })
    };
    commands
        .iter()
        .enumerate()
        .filter(|(index, command)| !superseded(*index, command))
        .map(|(_, command)| command.clone())
        .collect()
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
            shared: Arc::new(Mutex::new(Shared::new(IconFinder::for_session(
                ICON_PIXELS,
            )))),
            syncing: Arc::new(Mutex::new(())),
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
        // Ends when the window, and with it the sender, is gone. Commands
        // that queued up while the engine was answering an earlier one are
        // thinned out first: only the last position of a fader matters.
        while let Ok(first) = commands.recv() {
            let waiting: Vec<Command> = std::iter::once(first).chain(commands.try_iter()).collect();
            for command in coalesce(&waiting) {
                zbus::block_on(client.run(command));
            }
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

    fn stream(id: u32, key: &str, volume: f64) -> Stream {
        Stream {
            id,
            app_key: key.into(),
            app_name: key.into(),
            icon_name: String::new(),
            title: String::new(),
            volume,
            muted: false,
            active: true,
        }
    }

    fn shared() -> Shared {
        Shared::new(IconFinder::for_session(ICON_PIXELS))
    }

    #[test]
    fn changes_heard_while_reading_a_snapshot_are_kept() {
        let mut shared = shared();
        shared.journal = Some(Vec::new());
        // Signals handled before the GetStreams answer was applied.
        shared.apply(Change::Upsert(stream(3, "new", 0.5)));
        shared.apply(Change::Remove(2));
        // The snapshot was made before either change.
        shared.replace([stream(1, "a", 1.0), stream(2, "gone", 1.0)]);
        let keys: Vec<String> = shared.apps().iter().map(|app| app.key.clone()).collect();
        assert_eq!(keys, ["a", "new"]);
        assert!(shared.journal.is_none());
        // After the snapshot, changes are not journaled any more.
        shared.apply(Change::Remove(3));
        assert!(shared.journal.is_none());
        assert_eq!(shared.apps().len(), 1);
    }

    #[test]
    fn the_app_list_follows_every_change() {
        let mut shared = shared();
        shared.replace([stream(1, "a", 0.2)]);
        assert!((shared.apps()[0].volume - 0.2).abs() < 1e-9);
        shared.apply(Change::Upsert(stream(1, "a", 0.7)));
        assert!((shared.apps()[0].volume - 0.7).abs() < 1e-9);
        shared.clear();
        assert_eq!(shared.apps(), []);
    }

    #[test]
    fn only_the_last_position_of_each_fader_is_sent() {
        let commands = vec![
            Command::SetAppVolume("a".into(), 0.1),
            Command::SetAppVolume("b".into(), 0.2),
            Command::SetAppMute("a".into(), true),
            Command::SetAppVolume("a".into(), 0.3),
            Command::SetOutputVolume(0.4),
            Command::WatchLevels(true),
            Command::SetOutputVolume(0.5),
            Command::SetAppVolume("a".into(), 0.6),
        ];
        assert_eq!(
            coalesce(&commands),
            vec![
                Command::SetAppVolume("b".into(), 0.2),
                Command::SetAppMute("a".into(), true),
                Command::WatchLevels(true),
                Command::SetOutputVolume(0.5),
                Command::SetAppVolume("a".into(), 0.6),
            ]
        );
    }
}
