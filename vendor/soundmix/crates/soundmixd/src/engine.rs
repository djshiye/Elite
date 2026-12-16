//! The mixer engine: one task that owns the audio-server connection and the
//! authoritative list of streams and outputs.
//!
//! It is driven entirely by events: subscription events from the audio
//! server, commands from the D-Bus layer and peak data from meter streams.
//! Nothing is polled. If the audio server goes away the engine reconnects
//! with a backoff and reports every stream as removed in the meantime.

use std::{
    collections::{BTreeMap, HashMap},
    ffi::CString,
    path::PathBuf,
    time::Duration,
};

use pulseaudio::protocol::{
    ChannelMap, ChannelVolume, Command, CreateRecordStreamReply, GetSinkInfo, Prop, Props,
    PulseError, RecordStreamParams, SampleFormat, SampleSpec, ServerInfo, SetDeviceMuteParams,
    SetDeviceVolumeParams, SetStreamMuteParams, SetStreamVolumeParams, SinkInfo, SinkInputInfo,
    SubscriptionEventFacility as Facility, SubscriptionEventType as Change, SubscriptionMask,
    Volume, stream::BufferAttr, stream::StreamFlags,
};
use tokio::{
    sync::{mpsc, oneshot},
    time::Instant,
};

use crate::{
    desktop::DesktopIndex,
    model::{
        AppHints, AppIdentity, OUTPUT_LEVEL_ID, OutputInfo, StreamInfo, clean_text,
        resolve_identity, scale_raw, ui_volume,
    },
    pulse::{Conn, ConnError, Incoming},
};

pub const APP_NAME: &str = "SoundMix";
pub const APP_ID: &str = "io.github.djshiye.SoundMix";
const APP_ICON: &str = "audio-volume-high";

/// Meter refresh ceiling: at most this many `Levels` signals per second.
const LEVELS_PER_SECOND: u32 = 30;
/// A lookup miss may trigger a fresh scan of the desktop entries (a new app
/// was installed), at most this often.
const RESCAN_INTERVAL: Duration = Duration::from_secs(30);
/// Rate of the server-side peak streams. Far above the signal rate on
/// purpose: PipeWire only starts delivering a peak stream after a number of
/// samples, so at 30 Hz a meter could take seconds to come alive. At 480 Hz
/// it starts within a tenth of a second and still costs 2 kB/s per stream.
const METER_SAMPLE_RATE: u32 = 480;
/// Bytes per meter packet: four peak samples. Measured on PipeWire with ten
/// apps playing: one sample per packet wakes the engine 500 times a second;
/// sixteen samples (one packet per `Levels` period) wakes it 130 times but
/// some meters then take up to four seconds to start. Four samples start
/// every meter within a quarter of a second at 280 wake-ups a second, about
/// 1 % of one core.
const METER_FRAGMENT_BYTES: u32 = 16;
/// Rounded up, so the ceiling is never exceeded.
const LEVELS_INTERVAL: Duration =
    Duration::from_micros(1_000_000_u64.div_ceil(LEVELS_PER_SECOND as u64));
const RECONNECT_MIN: Duration = Duration::from_millis(250);
const RECONNECT_MAX: Duration = Duration::from_secs(5);

#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum EngineError {
    #[error("no such stream or output")]
    NotFound,
    #[error("this stream does not allow volume changes")]
    NotSupported,
    #[error("the audio server is not available")]
    Unavailable,
    #[error("the audio server refused the request: {0}")]
    Failed(String),
}

type Reply<T> = oneshot::Sender<Result<T, EngineError>>;

#[derive(Debug)]
pub enum Cmd {
    Streams(oneshot::Sender<Vec<StreamInfo>>),
    Outputs(oneshot::Sender<Vec<OutputInfo>>),
    /// Which audio server answers: `pipewire`, `pulseaudio`, or empty while disconnected.
    Backend(oneshot::Sender<&'static str>),
    SetVolume {
        id: u32,
        volume: f64,
        reply: Reply<()>,
    },
    SetMute {
        id: u32,
        muted: bool,
        reply: Reply<()>,
    },
    SetAppVolume {
        app_key: String,
        volume: f64,
        reply: Reply<()>,
    },
    SetAppMute {
        app_key: String,
        muted: bool,
        reply: Reply<()>,
    },
    SetOutputVolume {
        volume: f64,
        reply: Reply<()>,
    },
    SetOutputMute {
        muted: bool,
        reply: Reply<()>,
    },
    SetDefaultOutput {
        name: CString,
        reply: Reply<()>,
    },
    /// Turn live meters on or off. Meters cost nothing while off.
    SetMetering(bool),
}

#[derive(Debug, Clone, PartialEq)]
pub enum Event {
    StreamAdded(StreamInfo),
    StreamChanged(StreamInfo),
    StreamRemoved(u32),
    OutputChanged(OutputInfo),
    /// The list of outputs, or a property of one of them, changed.
    OutputsChanged,
    Levels(Vec<(u32, f64)>),
    /// The meter streams the engine has open on the audio server changed.
    /// Each entry is the server's own index of one of them (what `pactl list
    /// source-outputs` shows), sorted. Empty while nothing is metered.
    MeterStreams(Vec<u32>),
}

#[derive(Debug)]
struct Tracked {
    info: StreamInfo,
    hints: AppHints,
    identity: AppIdentity,
    raw: Vec<u32>,
    sink_index: u32,
    writable: bool,
}

#[derive(Debug)]
struct Sink {
    info: OutputInfo,
    raw: Vec<u32>,
    monitor_source: Option<u32>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Meter {
    channel: u32,
    /// The audio server's index of this stream among its recording streams.
    server_index: u32,
    /// The sink whose monitor feeds this meter; a move means a new meter.
    sink_index: u32,
}

/// Outcome of one connected session.
enum SessionEnd {
    /// Every command sender is gone: the daemon is shutting down.
    Shutdown,
    Lost(ConnError),
}

/// Where the background read of the desktop entries stands.
#[derive(Debug, Clone, Copy)]
enum Scan {
    /// Tests never read the machine's desktop entries.
    #[cfg(test)]
    Off,
    Idle {
        last: Option<Instant>,
    },
    Running,
}

#[derive(Debug)]
pub struct Engine {
    cmds: mpsc::Receiver<Cmd>,
    events: mpsc::Sender<Event>,
    /// Test hook: connect here instead of the session's audio server.
    socket: Option<PathBuf>,
    desktop: DesktopIndex,
    /// Desktop entries are read on a blocking thread and arrive here.
    scans_tx: mpsc::Sender<DesktopIndex>,
    scans_rx: mpsc::Receiver<DesktopIndex>,
    scan: Scan,
    online: bool,
    /// Keyed by the audio server's stream index.
    streams: BTreeMap<u32, Tracked>,
    sinks: BTreeMap<u32, Sink>,
    default_sink: Option<String>,
    backend: &'static str,
    last_output: Option<OutputInfo>,
    last_outputs: Vec<OutputInfo>,
    metering: bool,
    /// Keyed by level id (stream id, or 0 for the output).
    meters: HashMap<u32, Meter>,
    /// What the last `MeterStreams` event said, so only changes are reported.
    published_meters: Vec<u32>,
    last_levels: HashMap<u32, f64>,
    levels_due: Option<Instant>,
    last_levels_at: Instant,
}

/// Stream ids are the server index plus one, so that 0 stays free for the
/// output in `Levels`.
const fn id_of(index: u32) -> u32 {
    index.wrapping_add(1)
}

const fn index_of(id: u32) -> Option<u32> {
    id.checked_sub(1)
}

impl Engine {
    #[must_use]
    pub fn new(cmds: mpsc::Receiver<Cmd>, events: mpsc::Sender<Event>) -> Self {
        let (scans_tx, scans_rx) = mpsc::channel(1);
        Self {
            cmds,
            events,
            socket: None,
            desktop: DesktopIndex::default(),
            scans_tx,
            scans_rx,
            scan: Scan::Idle { last: None },
            online: false,
            streams: BTreeMap::new(),
            sinks: BTreeMap::new(),
            default_sink: None,
            backend: "",
            last_output: None,
            last_outputs: Vec::new(),
            metering: false,
            meters: HashMap::new(),
            published_meters: Vec::new(),
            last_levels: HashMap::new(),
            levels_due: None,
            last_levels_at: Instant::now(),
        }
    }

    /// An engine for tests: it talks to the given socket and never reads
    /// the machine's desktop entries.
    #[cfg(test)]
    fn for_test(socket: PathBuf, cmds: mpsc::Receiver<Cmd>, events: mpsc::Sender<Event>) -> Self {
        Self {
            socket: Some(socket),
            scan: Scan::Off,
            ..Self::new(cmds, events)
        }
    }

    /// Runs until every [`Cmd`] sender is dropped.
    pub async fn run(mut self) {
        self.request_scan();
        let mut backoff = RECONNECT_MIN;
        loop {
            let connected_at = Instant::now();
            match self.session().await {
                SessionEnd::Shutdown => return,
                // Said once per outage, not once per retry.
                SessionEnd::Lost(error) if self.online => {
                    self.online = false;
                    tracing::warn!(%error, "audio server connection lost, reconnecting in the background");
                }
                SessionEnd::Lost(error) => {
                    tracing::debug!(%error, "audio server not reachable yet");
                }
            }
            self.forget_everything().await;

            if connected_at.elapsed() > RECONNECT_MAX {
                backoff = RECONNECT_MIN;
            }
            if !self.serve_offline(backoff).await {
                return;
            }
            backoff = (backoff * 2).min(RECONNECT_MAX);
        }
    }

    /// Starts a scan of the desktop entries on a blocking thread, unless one
    /// is running or the last one is recent. The engine task never reads the
    /// disk itself.
    fn request_scan(&mut self) {
        match self.scan {
            Scan::Idle { last } if last.is_none_or(|at| at.elapsed() >= RESCAN_INTERVAL) => {}
            _ => return,
        }
        self.scan = Scan::Running;
        let done = self.scans_tx.clone();
        tokio::task::spawn_blocking(move || {
            let _ = done.blocking_send(DesktopIndex::scan());
        });
    }

    /// Takes a finished scan and corrects the names and icons it improves.
    async fn adopt_scan(&mut self, index: DesktopIndex) {
        self.desktop = index;
        self.scan = Scan::Idle {
            last: Some(Instant::now()),
        };

        let mut changed = Vec::new();
        for (&index, stream) in &mut self.streams {
            let entry = self.desktop.lookup(&stream.hints);
            let identity = resolve_identity(&stream.hints, entry.as_ref(), index);
            if identity != stream.identity {
                stream.info.app_key.clone_from(&identity.app_key);
                stream.info.app_name.clone_from(&identity.app_name);
                stream.info.app_id.clone_from(&identity.app_id);
                stream.info.icon_name.clone_from(&identity.icon_name);
                stream.identity = identity;
                changed.push(stream.info.clone());
            }
        }
        for info in changed {
            self.emit(Event::StreamChanged(info)).await;
        }
    }

    async fn session(&mut self) -> SessionEnd {
        let socket = match self.socket.clone().map_or_else(Conn::default_socket, Ok) {
            Ok(socket) => socket,
            Err(error) => return SessionEnd::Lost(error),
        };
        let (conn, mut incoming) = match Conn::connect(&socket, APP_NAME, APP_ID, APP_ICON).await {
            Ok(connected) => connected,
            Err(error) => return SessionEnd::Lost(error),
        };
        let mask = SubscriptionMask::SINK_INPUT | SubscriptionMask::SINK | SubscriptionMask::SERVER;
        if let Err(error) = conn.ack(Command::Subscribe(mask)).await {
            return SessionEnd::Lost(error);
        }
        if let Err(error) = self.resync(&conn).await {
            return SessionEnd::Lost(error);
        }
        tracing::info!(
            streams = self.streams.len(),
            outputs = self.sinks.len(),
            "connected to the audio server"
        );

        loop {
            let levels_due = self.levels_due;
            let step = tokio::select! {
                cmd = self.cmds.recv() => match cmd {
                    Some(cmd) => self.handle_cmd(&conn, cmd).await,
                    None => return SessionEnd::Shutdown,
                },
                pushed = incoming.recv() => match pushed {
                    Some(pushed) => self.handle_incoming(&conn, pushed).await,
                    None => Err(ConnError::Closed),
                },
                Some(index) = self.scans_rx.recv() => {
                    self.adopt_scan(index).await;
                    Ok(())
                }
                () = conn.peaks_ready(), if self.metering && levels_due.is_none() => {
                    self.levels_due = Some(self.last_levels_at + LEVELS_INTERVAL);
                    Ok(())
                }
                () = sleep_until_some(levels_due), if levels_due.is_some() => {
                    self.flush_levels(&conn);
                    Ok(())
                }
            };
            let step = match step {
                Ok(()) if conn.take_overflow() => self.resync(&conn).await,
                other => other,
            };
            if let Err(error) = step {
                return SessionEnd::Lost(error);
            }
        }
    }

    /// Answers commands while there is no audio server. Returns `false` on shutdown.
    async fn serve_offline(&mut self, wait: Duration) -> bool {
        let deadline = Instant::now() + wait;
        loop {
            tokio::select! {
                () = tokio::time::sleep_until(deadline) => return true,
                Some(index) = self.scans_rx.recv() => self.adopt_scan(index).await,
                cmd = self.cmds.recv() => match cmd {
                    None => return false,
                    Some(Cmd::Streams(reply)) => drop(reply.send(Vec::new())),
                    Some(Cmd::Outputs(reply)) => drop(reply.send(Vec::new())),
                    Some(Cmd::Backend(reply)) => drop(reply.send("")),
                    Some(Cmd::SetMetering(on)) => self.metering = on,
                    Some(
                        Cmd::SetVolume { reply, .. }
                        | Cmd::SetMute { reply, .. }
                        | Cmd::SetAppVolume { reply, .. }
                        | Cmd::SetAppMute { reply, .. }
                        | Cmd::SetOutputVolume { reply, .. }
                        | Cmd::SetOutputMute { reply, .. }
                        | Cmd::SetDefaultOutput { reply, .. },
                    ) => drop(reply.send(Err(EngineError::Unavailable))),
                },
            }
        }
    }

    async fn forget_everything(&mut self) {
        let gone: Vec<u32> = self.streams.keys().copied().collect();
        self.streams.clear();
        self.sinks.clear();
        self.meters.clear();
        self.publish_meters().await;
        self.last_levels.clear();
        self.levels_due = None;
        self.default_sink = None;
        self.backend = "";
        self.last_output = None;
        if !std::mem::take(&mut self.last_outputs).is_empty() {
            self.emit(Event::OutputsChanged).await;
        }
        for index in gone {
            self.emit(Event::StreamRemoved(id_of(index))).await;
        }
    }

    async fn emit(&self, event: Event) {
        // The receiver only goes away at shutdown.
        let _ = self.events.send(event).await;
    }

    // ---- commands -------------------------------------------------------

    async fn handle_cmd(&mut self, conn: &Conn, cmd: Cmd) -> Result<(), ConnError> {
        match cmd {
            Cmd::Streams(reply) => {
                let _ = reply.send(self.streams.values().map(|t| t.info.clone()).collect());
                Ok(())
            }
            Cmd::Outputs(reply) => {
                let _ = reply.send(self.sinks.values().map(|s| s.info.clone()).collect());
                Ok(())
            }
            Cmd::Backend(reply) => {
                let _ = reply.send(self.backend);
                Ok(())
            }
            Cmd::SetVolume { id, volume, reply } => {
                let targets = self.stream_by_id(id);
                finish(reply, self.set_stream_volumes(conn, &targets, volume).await)
            }
            Cmd::SetMute { id, muted, reply } => {
                let targets = self.stream_by_id(id);
                finish(reply, self.set_stream_mutes(conn, &targets, muted).await)
            }
            Cmd::SetAppVolume {
                app_key,
                volume,
                reply,
            } => {
                let targets = self.streams_by_app(&app_key);
                finish(reply, self.set_stream_volumes(conn, &targets, volume).await)
            }
            Cmd::SetAppMute {
                app_key,
                muted,
                reply,
            } => {
                let targets = self.streams_by_app(&app_key);
                finish(reply, self.set_stream_mutes(conn, &targets, muted).await)
            }
            Cmd::SetOutputVolume { volume, reply } => {
                finish(reply, self.set_output_volume(conn, volume).await)
            }
            Cmd::SetOutputMute { muted, reply } => {
                finish(reply, self.set_output_mute(conn, muted).await)
            }
            Cmd::SetDefaultOutput { name, reply } => {
                finish(reply, self.set_default_output(conn, name).await)
            }
            Cmd::SetMetering(on) => {
                self.metering = on;
                self.reconcile_meters(conn).await
            }
        }
    }

    fn stream_by_id(&self, id: u32) -> Vec<u32> {
        index_of(id)
            .filter(|index| self.streams.contains_key(index))
            .into_iter()
            .collect()
    }

    fn streams_by_app(&self, app_key: &str) -> Vec<u32> {
        self.streams
            .iter()
            .filter(|(_, t)| t.info.app_key == app_key)
            .map(|(&index, _)| index)
            .collect()
    }

    /// Sets the volume of every target that allows it. Streams with a fixed
    /// volume are skipped; the call only fails if none could be changed.
    async fn set_stream_volumes(
        &self,
        conn: &Conn,
        targets: &[u32],
        volume: f64,
    ) -> Result<(), ConnError> {
        if targets.is_empty() {
            return Err(ConnError::Server(PulseError::NoEntity));
        }
        let writable: Vec<(u32, &Tracked)> = targets
            .iter()
            .filter_map(|index| self.streams.get(index).map(|stream| (*index, stream)))
            .filter(|(_, stream)| stream.writable)
            .collect();
        if writable.is_empty() {
            return Err(ConnError::Server(PulseError::NotSupported));
        }
        let mut outcome = Applied::default();
        for (index, stream) in writable {
            let set = Command::SetSinkInputVolume(SetStreamVolumeParams {
                index,
                volume: channel_volume(&scale_raw(&stream.raw, volume)),
            });
            outcome.record(conn.ack(set).await)?;
        }
        outcome.finish()
    }

    async fn set_stream_mutes(
        &self,
        conn: &Conn,
        targets: &[u32],
        mute: bool,
    ) -> Result<(), ConnError> {
        if targets.is_empty() {
            return Err(ConnError::Server(PulseError::NoEntity));
        }
        let mut outcome = Applied::default();
        for &index in targets {
            let set = Command::SetSinkInputMute(SetStreamMuteParams { index, mute });
            outcome.record(conn.ack(set).await)?;
        }
        outcome.finish()
    }

    fn default_sink(&self) -> Option<(u32, &Sink)> {
        let name = self.default_sink.as_deref()?;
        self.sinks
            .iter()
            .find(|(_, sink)| sink.info.name == name)
            .map(|(&index, sink)| (index, sink))
    }

    async fn set_output_volume(&self, conn: &Conn, volume: f64) -> Result<(), ConnError> {
        let (index, sink) = self
            .default_sink()
            .ok_or(ConnError::Server(PulseError::NoEntity))?;
        conn.ack(Command::SetSinkVolume(SetDeviceVolumeParams {
            device_index: Some(index),
            device_name: None,
            volume: channel_volume(&scale_raw(&sink.raw, volume)),
        }))
        .await
    }

    async fn set_output_mute(&self, conn: &Conn, mute: bool) -> Result<(), ConnError> {
        let (index, _) = self
            .default_sink()
            .ok_or(ConnError::Server(PulseError::NoEntity))?;
        conn.ack(Command::SetSinkMute(SetDeviceMuteParams {
            device_index: Some(index),
            device_name: None,
            mute,
        }))
        .await
    }

    async fn set_default_output(&self, conn: &Conn, name: CString) -> Result<(), ConnError> {
        // Only names we handed out ourselves are accepted.
        let known = name
            .to_str()
            .is_ok_and(|n| self.sinks.values().any(|s| s.info.name == n));
        if !known {
            return Err(ConnError::Server(PulseError::NoEntity));
        }
        conn.ack(Command::SetDefaultSink(name)).await
    }

    // ---- server events --------------------------------------------------

    async fn handle_incoming(&mut self, conn: &Conn, pushed: Incoming) -> Result<(), ConnError> {
        match pushed {
            Incoming::RecordStreamGone(channel) => {
                tracing::debug!(channel, "meter closed by the audio server");
                let closed: Vec<u32> = self
                    .meters
                    .iter()
                    .filter(|(_, meter)| meter.channel == channel)
                    .map(|(&id, _)| id)
                    .collect();
                for id in closed {
                    self.meters.remove(&id);
                    self.let_level_fall(id);
                }
                conn.forget_peaks(channel);
                self.publish_meters().await;
                Ok(())
            }
            Incoming::Event(event) => {
                // Server events carry no index: the server itself changed
                // (typically its default output).
                match (event.event_facility, event.event_type, event.index) {
                    (Facility::Server, _, _) => {
                        let server: ServerInfo = conn.request(Command::GetServerInfo).await?;
                        self.store_server(&server);
                    }
                    (Facility::SinkInput, Change::Removed, Some(index)) => {
                        self.remove_stream(index).await;
                    }
                    (Facility::SinkInput, _, Some(index)) => {
                        self.refresh_stream(conn, index).await?;
                    }
                    (Facility::Sink, Change::Removed, Some(index)) => {
                        self.sinks.remove(&index);
                    }
                    (Facility::Sink, _, Some(index)) => {
                        let query = Command::GetSinkInfo(GetSinkInfo {
                            index: Some(index),
                            name: None,
                        });
                        match optional(conn.request::<SinkInfo>(query).await)? {
                            Some(info) => self.store_sink(&info),
                            None => drop(self.sinks.remove(&index)),
                        }
                    }
                    _ => return Ok(()),
                }
                self.announce_output().await;
                self.reconcile_meters(conn).await
            }
        }
    }

    /// Reloads everything and reports the differences. Used on connect and
    /// whenever events were dropped.
    async fn resync(&mut self, conn: &Conn) -> Result<(), ConnError> {
        let server: ServerInfo = conn.request(Command::GetServerInfo).await?;
        let sinks: Vec<SinkInfo> = conn.request(Command::GetSinkInfoList).await?;
        let inputs: Vec<SinkInputInfo> = conn.request(Command::GetSinkInputInfoList).await?;

        self.sinks.clear();
        for sink in &sinks {
            self.store_sink(sink);
        }
        self.store_server(&server);
        self.announce_output().await;

        let stale: Vec<u32> = self
            .streams
            .keys()
            .copied()
            .filter(|index| !inputs.iter().any(|input| input.index == *index))
            .collect();
        for index in stale {
            self.remove_stream(index).await;
        }
        for input in &inputs {
            self.store_stream(input).await;
        }
        self.reconcile_meters(conn).await
    }

    async fn refresh_stream(&mut self, conn: &Conn, index: u32) -> Result<(), ConnError> {
        match optional(
            conn.request::<SinkInputInfo>(Command::GetSinkInputInfo(index))
                .await,
        )? {
            Some(input) => self.store_stream(&input).await,
            None => self.remove_stream(index).await,
        }
        Ok(())
    }

    async fn remove_stream(&mut self, index: u32) {
        if self.streams.remove(&index).is_some() {
            self.emit(Event::StreamRemoved(id_of(index))).await;
        }
    }

    async fn store_stream(&mut self, input: &SinkInputInfo) {
        // Short notification sounds are not something to mix.
        if prop(&input.props, Prop::MediaRole) == "event" {
            self.remove_stream(input.index).await;
            return;
        }

        let hints = AppHints {
            app_id: first_prop(
                &input.props,
                &[c"application.id", c"pipewire.access.portal.app_id"],
            ),
            app_name: prop(&input.props, Prop::ApplicationName),
            icon_name: prop(&input.props, Prop::ApplicationIconName),
            binary: prop(&input.props, Prop::ApplicationProcessBinary),
        };
        // Desktop entries are only consulted when the identity hints change,
        // not on every volume step.
        let identity = match self.streams.get(&input.index) {
            Some(known) if known.hints == hints => known.identity.clone(),
            _ => {
                let entry = self.desktop.lookup(&hints);
                if entry.is_none() {
                    // Perhaps the app was installed after the last scan.
                    self.request_scan();
                }
                resolve_identity(&hints, entry.as_ref(), input.index)
            }
        };

        let raw: Vec<u32> = input
            .cvolume
            .channels()
            .iter()
            .map(Volume::as_u32)
            .collect();
        let info = StreamInfo {
            id: id_of(input.index),
            app_key: identity.app_key.clone(),
            app_name: identity.app_name.clone(),
            app_id: identity.app_id.clone(),
            icon_name: identity.icon_name.clone(),
            title: clean_text(&input.name.to_string_lossy()),
            volume: ui_volume(&raw),
            muted: input.muted,
            active: !input.corked,
            pid: prop(&input.props, Prop::ApplicationProcessId)
                .parse()
                .unwrap_or(0),
        };
        let tracked = Tracked {
            info: info.clone(),
            hints,
            identity,
            raw,
            sink_index: input.sink_index,
            writable: input.has_volume && input.volume_writable,
        };

        match self.streams.insert(input.index, tracked) {
            None => self.emit(Event::StreamAdded(info)).await,
            Some(previous) if previous.info != info => self.emit(Event::StreamChanged(info)).await,
            Some(_) => {}
        }
    }

    fn store_sink(&mut self, sink: &SinkInfo) {
        let raw: Vec<u32> = sink.cvolume.channels().iter().map(Volume::as_u32).collect();
        let name = clean_text(&sink.name.to_string_lossy());
        let description = sink
            .description
            .as_ref()
            .map(|d| clean_text(&d.to_string_lossy()))
            .filter(|d| !d.is_empty())
            .unwrap_or_else(|| name.clone());
        let port = sink
            .ports
            .get(sink.active_port)
            .map(|p| p.name.to_string_lossy().to_lowercase())
            .unwrap_or_default();
        let info = OutputInfo {
            is_default: self.default_sink.as_deref() == Some(name.as_str()),
            icon_name: output_icon(&prop(&sink.props, Prop::DeviceFormFactor), &port, &name)
                .to_owned(),
            volume: ui_volume(&raw),
            muted: sink.muted,
            name,
            description,
        };
        self.sinks.insert(
            sink.index,
            Sink {
                info,
                raw,
                monitor_source: sink.monitor_source_index,
            },
        );
    }

    fn store_server(&mut self, server: &ServerInfo) {
        let server_name = server
            .server_name
            .as_ref()
            .map(|name| name.to_string_lossy().to_lowercase())
            .unwrap_or_default();
        self.backend = if server_name.contains("pipewire") {
            "pipewire"
        } else {
            "pulseaudio"
        };
        self.default_sink = server
            .default_sink_name
            .as_ref()
            .map(|name| clean_text(&name.to_string_lossy()));
        self.refresh_default_flags();
    }

    fn refresh_default_flags(&mut self) {
        let default = self.default_sink.as_deref();
        for sink in self.sinks.values_mut() {
            sink.info.is_default = default == Some(sink.info.name.as_str());
        }
    }

    /// Tells clients what changed about the outputs since they last heard:
    /// `OutputChanged` for the default one, `OutputsChanged` for the list.
    async fn announce_output(&mut self) {
        let current = self.default_sink().map(|(_, sink)| sink.info.clone());
        if current != self.last_output {
            self.last_output.clone_from(&current);
            if let Some(output) = current {
                self.emit(Event::OutputChanged(output)).await;
            }
        }
        let all: Vec<OutputInfo> = self.sinks.values().map(|sink| sink.info.clone()).collect();
        if all != self.last_outputs {
            self.last_outputs = all;
            self.emit(Event::OutputsChanged).await;
        }
    }

    // ---- meters ---------------------------------------------------------

    /// Opens and closes peak-detect streams so that exactly the playing
    /// streams and the default output are metered, and only while a client
    /// is watching.
    async fn reconcile_meters(&mut self, conn: &Conn) -> Result<(), ConnError> {
        // level id -> (sink index, monitor source, stream index)
        let mut wanted: HashMap<u32, (u32, u32, Option<u32>)> = HashMap::new();
        if self.metering {
            if let Some((index, sink)) = self.default_sink()
                && let Some(monitor) = sink.monitor_source
            {
                wanted.insert(OUTPUT_LEVEL_ID, (index, monitor, None));
            }
            for (&index, stream) in &self.streams {
                if stream.info.active
                    && let Some(monitor) = self
                        .sinks
                        .get(&stream.sink_index)
                        .and_then(|s| s.monitor_source)
                {
                    wanted.insert(stream.info.id, (stream.sink_index, monitor, Some(index)));
                }
            }
        }

        let obsolete: Vec<u32> = self
            .meters
            .iter()
            .filter(|(id, meter)| wanted.get(id).is_none_or(|w| w.0 != meter.sink_index))
            .map(|(&id, _)| id)
            .collect();
        for id in obsolete {
            if let Some(meter) = self.meters.remove(&id) {
                conn.forget_peaks(meter.channel);
                // The stream may already be gone on the server: that is fine.
                optional(conn.ack(Command::DeleteRecordStream(meter.channel)).await)?;
            }
            self.let_level_fall(id);
        }
        if !self.metering {
            self.last_levels.clear();
            self.levels_due = None;
        }

        for (id, (sink_index, monitor, input)) in wanted {
            if self.meters.contains_key(&id) {
                continue;
            }
            match conn
                .request::<CreateRecordStreamReply>(Command::CreateRecordStream(meter_params(
                    monitor, input,
                )))
                .await
            {
                Ok(created) => {
                    tracing::debug!(id, channel = created.channel, "meter opened");
                    self.meters.insert(
                        id,
                        Meter {
                            channel: created.channel,
                            server_index: created.stream_index,
                            sink_index,
                        },
                    );
                }
                Err(ConnError::Server(error)) => {
                    tracing::debug!(id, ?error, "could not meter this stream");
                }
                Err(fatal) => return Err(fatal),
            }
        }
        self.publish_meters().await;
        Ok(())
    }

    /// Tells clients which of the audio server's recording streams are the
    /// engine's own meters, whenever that set changes. A desktop shows a
    /// "microphone in use" sign for recording streams; with this list it can
    /// tell these (which listen to what apps play, never to a microphone)
    /// from real recordings by exact identity instead of by name.
    async fn publish_meters(&mut self) {
        let mut open: Vec<u32> = self.meters.values().map(|m| m.server_index).collect();
        open.sort_unstable();
        if open != self.published_meters {
            self.published_meters.clone_from(&open);
            self.emit(Event::MeterStreams(open)).await;
        }
    }

    /// A meter that closes while it shows a level must not freeze there:
    /// schedule one more `Levels` signal, which reports it as zero.
    fn let_level_fall(&mut self, id: u32) {
        if self.metering && self.last_levels.get(&id).is_some_and(|&level| level > 0.0) {
            self.levels_due
                .get_or_insert(self.last_levels_at + LEVELS_INTERVAL);
        }
    }

    /// Sends the peaks gathered since the last flush as one `Levels` signal.
    /// Unchanged silence is not repeated.
    fn flush_levels(&mut self, conn: &Conn) {
        self.levels_due = None;
        self.last_levels_at = Instant::now();
        let peaks = conn.take_peaks();

        let mut levels: Vec<(u32, f64)> = self
            .meters
            .iter()
            .filter_map(|(&id, meter)| peaks.get(&meter.channel).map(|&peak| (id, f64::from(peak))))
            .collect();
        // Meters that closed since the last flush drop to zero once.
        levels.extend(
            self.last_levels
                .iter()
                .filter(|(id, level)| **level > 0.0 && !self.meters.contains_key(id))
                .map(|(&id, _)| (id, 0.0)),
        );
        levels.retain(|(id, level)| {
            *level > 0.0 || self.last_levels.get(id).is_some_and(|&l| l > 0.0)
        });
        self.last_levels
            .retain(|id, _| self.meters.contains_key(id));
        for &(id, level) in &levels {
            if self.meters.contains_key(&id) {
                self.last_levels.insert(id, level);
            }
        }
        if levels.is_empty() {
            return;
        }
        levels.sort_unstable_by_key(|&(id, _)| id);
        // Meters are best effort: if the D-Bus side is busy, skip a frame.
        let _ = self.events.try_send(Event::Levels(levels));
    }
}

async fn sleep_until_some(deadline: Option<Instant>) {
    match deadline {
        Some(deadline) => tokio::time::sleep_until(deadline).await,
        None => std::future::pending().await,
    }
}

/// Turns the outcome of a command into the client's reply. Only failures of
/// the connection itself are returned, so the caller can reconnect.
fn finish(reply: Reply<()>, outcome: Result<(), ConnError>) -> Result<(), ConnError> {
    let (answer, fatal) = match outcome {
        Ok(()) => (Ok(()), None),
        Err(ConnError::Server(PulseError::NoEntity)) => (Err(EngineError::NotFound), None),
        Err(ConnError::Server(PulseError::NotSupported)) => (Err(EngineError::NotSupported), None),
        Err(ConnError::Server(other)) => (Err(EngineError::Failed(format!("{other:?}"))), None),
        Err(fatal) => (Err(EngineError::Unavailable), Some(fatal)),
    };
    let _ = reply.send(answer);
    fatal.map_or(Ok(()), Err)
}

/// The result of applying one change to several streams. Every stream is
/// tried. The change counts as done if it reached at least one of them;
/// otherwise the caller gets the server's first refusal.
#[derive(Debug, Default)]
struct Applied {
    changed: bool,
    refusal: Option<PulseError>,
}

impl Applied {
    /// Notes one stream's outcome. Only a failure of the connection itself
    /// is returned: it ends the whole attempt.
    fn record(&mut self, outcome: Result<(), ConnError>) -> Result<(), ConnError> {
        match outcome {
            Ok(()) => self.changed = true,
            Err(ConnError::Server(refusal)) => {
                self.refusal.get_or_insert(refusal);
            }
            Err(fatal) => return Err(fatal),
        }
        Ok(())
    }

    fn finish(self) -> Result<(), ConnError> {
        match self.refusal {
            Some(refusal) if !self.changed => Err(ConnError::Server(refusal)),
            _ => Ok(()),
        }
    }
}

/// Maps "the server says this object does not exist" to `None`: objects
/// routinely vanish between an event and our follow-up question.
fn optional<T>(outcome: Result<T, ConnError>) -> Result<Option<T>, ConnError> {
    match outcome {
        Ok(value) => Ok(Some(value)),
        Err(ConnError::Server(_)) => Ok(None),
        Err(fatal) => Err(fatal),
    }
}

fn channel_volume(raw: &[u32]) -> ChannelVolume {
    let mut volume = ChannelVolume::empty();
    for &channel in raw {
        volume.push(Volume::from_u32_clamped(channel));
    }
    volume
}

fn prop(props: &Props, key: Prop) -> String {
    props.get(key).map(prop_text).unwrap_or_default()
}

fn first_prop(props: &Props, keys: &[&std::ffi::CStr]) -> String {
    keys.iter()
        .filter_map(|key| props.get_bytes(*key))
        .map(prop_text)
        .find(|value| !value.is_empty())
        .unwrap_or_default()
}

fn prop_text(bytes: &[u8]) -> String {
    let end = bytes.iter().position(|&b| b == 0).unwrap_or(bytes.len());
    clean_text(&String::from_utf8_lossy(&bytes[..end]))
}

/// A themed icon for an output, from its form factor and active port.
fn output_icon(form_factor: &str, port: &str, name: &str) -> &'static str {
    let hay = format!("{form_factor} {port} {name}").to_lowercase();
    if hay.contains("headset") || hay.contains("hands-free") {
        "audio-headset"
    } else if hay.contains("headphone") {
        "audio-headphones"
    } else if hay.contains("hdmi") || hay.contains("displayport") || hay.contains("tv") {
        "video-display"
    } else {
        "audio-speakers"
    }
}

/// A peak stream, the same technique `pavucontrol` uses: the server does
/// the peak detection and sends one 4-byte sample per period.
fn meter_params(monitor_source: u32, sink_input: Option<u32>) -> RecordStreamParams {
    let mut props = Props::new();
    props.set(Prop::MediaName, c"Peak detect");
    RecordStreamParams {
        sample_spec: SampleSpec {
            format: SampleFormat::Float32Le,
            channels: 1,
            sample_rate: METER_SAMPLE_RATE,
        },
        channel_map: ChannelMap::mono(),
        source_index: Some(monitor_source),
        source_name: None,
        buffer_attr: BufferAttr {
            fragment_size: METER_FRAGMENT_BYTES,
            ..BufferAttr::default()
        },
        flags: StreamFlags {
            peak_detect: true,
            adjust_latency: true,
            no_move: true,
            // Watching the output must not keep an idle device awake. A
            // stream meter must not be passive though: PipeWire does not
            // reliably schedule a passive node that hangs off another stream.
            no_inhibit_auto_suspend: sink_input.is_none(),
            ..StreamFlags::default()
        },
        direct_on_input_index: sink_input,
        cvolume: None,
        props,
        formats: Vec::new(),
    }
}

#[cfg(test)]
mod fake_server;
#[cfg(test)]
mod scenario_tests;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_leave_zero_for_the_output() {
        assert_eq!(id_of(0), 1);
        assert_eq!(index_of(1), Some(0));
        assert_eq!(index_of(OUTPUT_LEVEL_ID), None);
        assert_eq!(index_of(id_of(4_000_000)), Some(4_000_000));
    }

    #[test]
    fn prop_text_stops_at_nul_and_strips_controls() {
        assert_eq!(prop_text(b"Firefox\0junk"), "Firefox");
        assert_eq!(prop_text(b"a\x1b\x07b"), "ab");
        assert_eq!(prop_text(&[0xff, 0xfe, 0]), "\u{fffd}\u{fffd}");
        assert_eq!(prop_text(b""), "");
    }

    #[test]
    fn output_icons() {
        assert_eq!(output_icon("headphone", "", ""), "audio-headphones");
        assert_eq!(
            output_icon("", "analog-output-headphones", ""),
            "audio-headphones"
        );
        assert_eq!(output_icon("headset", "headphone", ""), "audio-headset");
        assert_eq!(output_icon("", "hdmi-output-0", ""), "video-display");
        assert_eq!(
            output_icon("internal", "analog-output-speaker", ""),
            "audio-speakers"
        );
    }

    #[test]
    fn finish_only_propagates_connection_failures() {
        let (tx, mut rx) = oneshot::channel();
        assert!(finish(tx, Err(ConnError::Server(PulseError::NoEntity))).is_ok());
        assert_eq!(rx.try_recv().ok(), Some(Err(EngineError::NotFound)));

        let (tx, mut rx) = oneshot::channel();
        assert!(finish(tx, Err(ConnError::Closed)).is_err());
        assert_eq!(rx.try_recv().ok(), Some(Err(EngineError::Unavailable)));
    }

    #[test]
    fn meter_streams_ask_the_server_for_peaks_only() {
        let params = meter_params(9, Some(3));
        assert!(params.flags.peak_detect);
        assert_eq!(params.sample_spec.channels, 1);
        assert_eq!(params.buffer_attr.fragment_size, 16);
        assert_eq!(params.direct_on_input_index, Some(3));
    }
}
