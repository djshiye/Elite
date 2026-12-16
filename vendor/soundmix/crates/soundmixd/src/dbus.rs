//! The D-Bus face of the engine: `io.github.djshiye.SoundMix.Mixer1` on the
//! session bus.
//!
//! This layer validates every argument, forwards commands to the engine and
//! turns engine events into signals. It holds no audio state of its own. The
//! interface deliberately has no method that takes a path, runs a command or
//! reads a file.

use std::{
    collections::{HashMap, HashSet},
    ffi::CString,
    sync::{Arc, Mutex, PoisonError},
};

use futures_util::StreamExt;
use tokio::sync::{mpsc, oneshot};
use zbus::{Connection, Variant, fdo, interface, message::Header, object_server::SignalEmitter};

use crate::{
    engine::{Cmd, EngineError, Event},
    model::{MAX_TEXT_LEN, OutputInfo, StreamInfo, sanitize_volume},
};

pub const BUS_NAME: &str = "io.github.djshiye.SoundMix";
pub const OBJECT_PATH: &str = "/io/github/djshiye/SoundMix";
pub const API_VERSION: u32 = 1;
/// Upper bound on simultaneous meter watchers, so a misbehaving client
/// cannot grow the set without limit.
const MAX_WATCHERS: usize = 64;

type Dict = HashMap<&'static str, Variant<'static>>;

#[derive(Debug, zbus::DBusError)]
#[zbus(prefix = "io.github.djshiye.SoundMix.Error")]
pub enum Error {
    #[zbus(error)]
    ZBus(zbus::Error),
    InvalidArgs(String),
    NotFound(String),
    NotSupported(String),
    Unavailable(String),
    Failed(String),
}

impl From<EngineError> for Error {
    fn from(error: EngineError) -> Self {
        let text = error.to_string();
        match error {
            EngineError::NotFound => Self::NotFound(text),
            EngineError::NotSupported => Self::NotSupported(text),
            EngineError::Unavailable => Self::Unavailable(text),
            EngineError::Failed(_) => Self::Failed(text),
        }
    }
}

fn engine_gone() -> Error {
    Error::Unavailable("the mixer engine is shutting down".to_owned())
}

type Watchers = Arc<Mutex<HashSet<String>>>;
/// The engine's latest `MeterStreams` list. Kept on this side so that reading
/// the property never has to wait for the engine.
type MeterStreams = Arc<Mutex<Vec<u32>>>;

#[derive(Debug)]
pub struct Mixer {
    cmds: mpsc::Sender<Cmd>,
    watchers: Watchers,
    meter_streams: MeterStreams,
}

impl Mixer {
    #[must_use]
    pub fn new(cmds: mpsc::Sender<Cmd>) -> Self {
        Self {
            cmds,
            watchers: Watchers::default(),
            meter_streams: MeterStreams::default(),
        }
    }

    async fn query<T>(&self, make: impl FnOnce(oneshot::Sender<T>) -> Cmd) -> Result<T, Error> {
        let (tx, rx) = oneshot::channel();
        self.cmds.send(make(tx)).await.map_err(|_| engine_gone())?;
        rx.await.map_err(|_| engine_gone())
    }

    async fn act(
        &self,
        make: impl FnOnce(oneshot::Sender<Result<(), EngineError>>) -> Cmd,
    ) -> Result<(), Error> {
        self.query(make).await?.map_err(Error::from)
    }
}

fn checked_volume(volume: f64) -> Result<f64, Error> {
    sanitize_volume(volume).map_err(|e| Error::InvalidArgs(e.to_string()))
}

fn checked_text(what: &str, text: &str) -> Result<(), Error> {
    if text.is_empty() || text.len() > MAX_TEXT_LEN || text.chars().any(char::is_control) {
        return Err(Error::InvalidArgs(format!(
            "{what} must be 1 to {MAX_TEXT_LEN} bytes of printable text"
        )));
    }
    Ok(())
}

#[interface(name = "io.github.djshiye.SoundMix.Mixer1")]
impl Mixer {
    /// Every application stream that currently exists. Each record has the
    /// keys `id` (u), `app_key` (s), `app_name` (s), `app_id` (s),
    /// `icon_name` (s), `title` (s), `volume` (d), `muted` (b), `active` (b)
    /// and `pid` (u). Clients must ignore keys they do not know.
    #[zbus(out_args("streams"))]
    async fn get_streams(&self) -> Result<Vec<Dict>, Error> {
        Ok(self
            .query(Cmd::Streams)
            .await?
            .iter()
            .map(stream_dict)
            .collect())
    }

    /// Sets one stream's volume, `0.0` to `1.5`. Out-of-range values are
    /// clamped; NaN and infinities are refused. The change comes back to
    /// every client, the caller included, as `StreamChanged`: a UI should
    /// ignore that echo while the user is still dragging its slider.
    async fn set_volume(&self, id: u32, volume: f64) -> Result<(), Error> {
        let volume = checked_volume(volume)?;
        self.act(|reply| Cmd::SetVolume { id, volume, reply }).await
    }

    /// Mutes or unmutes one stream.
    async fn set_mute(&self, id: u32, muted: bool) -> Result<(), Error> {
        self.act(|reply| Cmd::SetMute { id, muted, reply }).await
    }

    /// Sets the volume of every stream of one application. Streams with a
    /// fixed volume are skipped; the call fails with `NotSupported` only if
    /// none of them could be changed.
    async fn set_app_volume(&self, app_key: &str, volume: f64) -> Result<(), Error> {
        checked_text("app_key", app_key)?;
        let (volume, app_key) = (checked_volume(volume)?, app_key.to_owned());
        self.act(|reply| Cmd::SetAppVolume {
            app_key,
            volume,
            reply,
        })
        .await
    }

    /// Mutes or unmutes every stream of one application.
    async fn set_app_mute(&self, app_key: &str, muted: bool) -> Result<(), Error> {
        checked_text("app_key", app_key)?;
        let app_key = app_key.to_owned();
        self.act(|reply| Cmd::SetAppMute {
            app_key,
            muted,
            reply,
        })
        .await
    }

    /// The default output device, with the keys `name` (s), `description`
    /// (s), `icon_name` (s), `volume` (d), `muted` (b) and `default` (b).
    #[zbus(out_args("output"))]
    async fn get_output(&self) -> Result<Dict, Error> {
        self.query(Cmd::Outputs)
            .await?
            .iter()
            .find(|output| output.is_default)
            .map(output_dict)
            .ok_or_else(|| Error::NotFound("there is no default output".to_owned()))
    }

    /// Every output device, in the same format as `GetOutput`.
    #[zbus(out_args("outputs"))]
    async fn list_outputs(&self) -> Result<Vec<Dict>, Error> {
        Ok(self
            .query(Cmd::Outputs)
            .await?
            .iter()
            .map(output_dict)
            .collect())
    }

    /// Sets the default output's volume, `0.0` to `1.5`.
    async fn set_output_volume(&self, volume: f64) -> Result<(), Error> {
        let volume = checked_volume(volume)?;
        self.act(|reply| Cmd::SetOutputVolume { volume, reply })
            .await
    }

    /// Mutes or unmutes the default output.
    async fn set_output_mute(&self, muted: bool) -> Result<(), Error> {
        self.act(|reply| Cmd::SetOutputMute { muted, reply }).await
    }

    /// Makes the output called `name` (as returned by `ListOutputs`) the default.
    async fn set_default_output(&self, name: &str) -> Result<(), Error> {
        checked_text("name", name)?;
        let name = CString::new(name)
            .map_err(|_| Error::InvalidArgs("name must not contain NUL".to_owned()))?;
        self.act(|reply| Cmd::SetDefaultOutput { name, reply })
            .await
    }

    /// Starts or stops `Levels` signals for the calling client. Meters run
    /// only while at least one client is watching, and a client that leaves
    /// the bus stops watching automatically.
    async fn watch_levels(
        &self,
        enable: bool,
        #[zbus(header)] header: Header<'_>,
    ) -> Result<(), Error> {
        let sender = header
            .sender()
            .ok_or_else(|| Error::InvalidArgs("the call has no sender".to_owned()))?
            .to_string();
        let watching = {
            let mut watchers = lock(&self.watchers);
            if enable {
                if watchers.len() >= MAX_WATCHERS && !watchers.contains(&sender) {
                    return Err(Error::Failed(
                        "too many clients are watching levels".to_owned(),
                    ));
                }
                watchers.insert(sender);
            } else {
                watchers.remove(&sender);
            }
            !watchers.is_empty()
        };
        self.cmds
            .send(Cmd::SetMetering(watching))
            .await
            .map_err(|_| engine_gone())
    }

    /// Version of this interface. Additions keep the number; anything
    /// incompatible gets a new interface name.
    #[zbus(property(emits_changed_signal = "const"))]
    #[allow(clippy::unused_self)]
    fn api_version(&self) -> u32 {
        API_VERSION
    }

    /// The audio server that answers: `pipewire` or `pulseaudio`. Empty
    /// while no audio server is reachable.
    #[zbus(property(emits_changed_signal = "false"))]
    async fn backend(&self) -> fdo::Result<String> {
        self.query(Cmd::Backend)
            .await
            .map(str::to_owned)
            .map_err(|_| fdo::Error::Failed("the mixer engine is shutting down".to_owned()))
    }

    /// A stream appeared. Carries the full stream record.
    #[zbus(signal)]
    async fn stream_added(emitter: &SignalEmitter<'_>, stream: Dict) -> zbus::Result<()>;

    /// Carries the full, updated stream record.
    #[zbus(signal)]
    async fn stream_changed(emitter: &SignalEmitter<'_>, stream: Dict) -> zbus::Result<()>;

    /// A stream went away.
    #[zbus(signal)]
    async fn stream_removed(emitter: &SignalEmitter<'_>, id: u32) -> zbus::Result<()>;

    /// The default output changed, or its volume or mute state did.
    #[zbus(signal)]
    async fn output_changed(emitter: &SignalEmitter<'_>, output: Dict) -> zbus::Result<()>;

    /// The list of outputs changed, or a property of one of them did. Call
    /// `ListOutputs` for the new state.
    #[zbus(signal)]
    async fn outputs_changed(emitter: &SignalEmitter<'_>) -> zbus::Result<()>;

    /// The audio server's own indexes of the meter streams the engine has
    /// open right now (the index `pactl list source-outputs` shows), sorted.
    /// Empty while nobody watches the levels. Meters listen to what apps
    /// play, never to a microphone; a desktop can use this list to tell them
    /// from real recordings exactly. Changes are announced with the standard
    /// `PropertiesChanged` signal, which carries the new list.
    #[zbus(property)]
    fn meter_streams(&self) -> Vec<u32> {
        lock(&self.meter_streams).clone()
    }

    /// `(id, peak 0.0..=1.0)` pairs, at most 30 times a second and only
    /// while a client is watching. Id 0 is the default output.
    #[zbus(signal)]
    async fn levels(emitter: &SignalEmitter<'_>, peaks: Vec<(u32, f64)>) -> zbus::Result<()>;
}

fn lock<T>(mutex: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

fn stream_dict(stream: &StreamInfo) -> Dict {
    HashMap::from([
        ("id", Variant::from(stream.id)),
        ("app_key", Variant::from(stream.app_key.clone())),
        ("app_name", Variant::from(stream.app_name.clone())),
        ("app_id", Variant::from(stream.app_id.clone())),
        ("icon_name", Variant::from(stream.icon_name.clone())),
        ("title", Variant::from(stream.title.clone())),
        ("volume", Variant::from(stream.volume)),
        ("muted", Variant::from(stream.muted)),
        ("active", Variant::from(stream.active)),
        ("pid", Variant::from(stream.pid)),
    ])
}

fn output_dict(output: &OutputInfo) -> Dict {
    HashMap::from([
        ("name", Variant::from(output.name.clone())),
        ("description", Variant::from(output.description.clone())),
        ("icon_name", Variant::from(output.icon_name.clone())),
        ("volume", Variant::from(output.volume)),
        ("muted", Variant::from(output.muted)),
        ("default", Variant::from(output.is_default)),
    ])
}

/// Claims the bus name and serves the mixer object.
pub async fn serve(cmds: mpsc::Sender<Cmd>) -> zbus::Result<(Connection, Watchers)> {
    let mixer = Mixer::new(cmds);
    let watchers = Arc::clone(&mixer.watchers);
    let connection = zbus::connection::Builder::session()
        .name(BUS_NAME)
        .serve_at(OBJECT_PATH, mixer)
        .build()
        .await?;
    Ok((connection, watchers))
}

/// Forwards engine events as D-Bus signals until the engine stops.
pub async fn pump_events(
    connection: Connection,
    mut events: mpsc::Receiver<Event>,
) -> zbus::Result<()> {
    let emitter = SignalEmitter::new(&connection, OBJECT_PATH)?;
    let mixer = connection
        .object_server()
        .interface::<_, Mixer>(OBJECT_PATH)
        .await?;
    while let Some(event) = events.recv().await {
        let sent = match event {
            Event::StreamAdded(stream) => Mixer::stream_added(&emitter, stream_dict(&stream)).await,
            Event::StreamChanged(stream) => {
                Mixer::stream_changed(&emitter, stream_dict(&stream)).await
            }
            Event::StreamRemoved(id) => Mixer::stream_removed(&emitter, id).await,
            Event::OutputChanged(output) => {
                Mixer::output_changed(&emitter, output_dict(&output)).await
            }
            Event::OutputsChanged => Mixer::outputs_changed(&emitter).await,
            Event::Levels(peaks) => Mixer::levels(&emitter, peaks).await,
            Event::MeterStreams(open) => {
                let mixer = mixer.get().await;
                *lock(&mixer.meter_streams) = open;
                mixer.meter_streams_changed(&emitter).await
            }
        };
        sent?;
    }
    Ok(())
}

/// Stops metering for clients that left the bus without saying goodbye.
pub async fn reap_watchers(
    connection: Connection,
    watchers: Watchers,
    cmds: mpsc::Sender<Cmd>,
) -> zbus::Result<()> {
    let bus = fdo::DBusProxy::new(&connection).await?;
    // Only "a name lost its owner" (empty new owner) is delivered: the bus
    // filters the rest, so other apps coming and going never wake us.
    let mut changes = bus.receive_name_owner_changed_with_args(&[(2, "")]).await?;
    while let Some(change) = changes.next().await {
        let Ok(args) = change.args() else { continue };
        if args.new_owner().is_some() {
            continue;
        }
        let now_empty = {
            let mut watchers = lock(&watchers);
            watchers.remove(args.name().as_str()) && watchers.is_empty()
        };
        if now_empty && cmds.send(Cmd::SetMetering(false)).await.is_err() {
            break;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn volumes_are_validated() {
        assert!(matches!(
            checked_volume(f64::NAN),
            Err(Error::InvalidArgs(_))
        ));
        assert!(matches!(checked_volume(0.5), Ok(v) if (v - 0.5).abs() < f64::EPSILON));
        assert!(matches!(checked_volume(9.0), Ok(v) if (v - 1.5).abs() < f64::EPSILON));
    }

    #[test]
    fn text_arguments_are_validated() {
        assert!(checked_text("k", "firefox").is_ok());
        assert!(checked_text("k", "").is_err());
        assert!(checked_text("k", "a\nb").is_err());
        assert!(checked_text("k", &"x".repeat(MAX_TEXT_LEN + 1)).is_err());
    }

    /// `data/dbus/*.xml` is the contract the UIs build against. It is
    /// generated from this file, and this test fails if the two drift apart.
    /// Regenerate with `SOUNDMIX_BLESS=1 cargo test`.
    #[test]
    fn interface_file_matches_the_code() {
        use zbus::object_server::Interface;

        let (cmds, _keep) = mpsc::channel(1);
        let mut xml = String::from(
            "<!DOCTYPE node PUBLIC \"-//freedesktop//DTD D-BUS Object Introspection 1.0//EN\"\n \"http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd\">\n<!-- Generated from crates/soundmixd/src/dbus.rs. Do not edit by hand. -->\n<node>\n",
        );
        Mixer::new(cmds).introspect_to_writer(&mut xml, 2);
        xml.push_str("</node>\n");

        let path = concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../data/dbus/io.github.djshiye.SoundMix.Mixer1.xml"
        );
        if std::env::var_os("SOUNDMIX_BLESS").is_some() {
            std::fs::write(path, &xml).unwrap_or_else(|e| unreachable!("{e}"));
        }
        assert_eq!(
            std::fs::read_to_string(path).ok().as_deref(),
            Some(xml.as_str())
        );
    }

    #[test]
    fn stream_dict_has_the_contract_keys() {
        let dict = stream_dict(&StreamInfo {
            id: 1,
            app_key: "k".into(),
            app_name: "n".into(),
            app_id: String::new(),
            icon_name: "i".into(),
            title: "t".into(),
            volume: 1.0,
            muted: false,
            active: true,
            pid: 0,
        });
        let mut keys: Vec<_> = dict.keys().copied().collect();
        keys.sort_unstable();
        assert_eq!(
            keys,
            [
                "active",
                "app_id",
                "app_key",
                "app_name",
                "icon_name",
                "id",
                "muted",
                "pid",
                "title",
                "volume"
            ]
        );
    }
}
