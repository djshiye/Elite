//! A scripted audio server for tests. It speaks the same native protocol as
//! PipeWire and PulseAudio, over a Unix socket in a private directory, and
//! behaves like the real ones where the engine depends on it: changes are
//! announced as subscription events, and objects that are gone answer
//! "no such entity".

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use std::{
    collections::BTreeMap,
    ffi::CString,
    io::Cursor,
    os::unix::fs::PermissionsExt,
    path::PathBuf,
    sync::{
        Arc, Mutex, MutexGuard,
        atomic::{AtomicU32, Ordering},
    },
};

use pulseaudio::protocol::{
    self, AuthReply, ChannelMap, ChannelVolume, Command, CreateRecordStreamReply, DESCRIPTOR_SIZE,
    Prop, Props, PulseError, RecordStreamParams, SampleFormat, SampleSpec, ServerInfo,
    SetClientNameReply, SinkInfo, SinkInputInfo, SubscriptionEvent,
    SubscriptionEventFacility as Facility, SubscriptionEventType as Change, Volume,
};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{UnixListener, UnixStream},
    sync::mpsc,
    task::JoinHandle,
};

const VERSION: u16 = protocol::MAX_VERSION;
/// Full volume in the server's raw units.
pub const NORM: u32 = 0x1_0000;

static NEXT_DIR: AtomicU32 = AtomicU32::new(0);

enum Out {
    Bytes(Vec<u8>),
    HangUp,
}

/// Everything the fake server knows, plus a record of what it was asked.
#[derive(Default)]
pub struct World {
    pub server_name: String,
    pub default_sink: String,
    pub sinks: BTreeMap<u32, SinkInfo>,
    pub inputs: BTreeMap<u32, SinkInputInfo>,
    /// Open meters: channel to what the engine asked for.
    pub meters: BTreeMap<u32, RecordStreamParams>,
    pub closed_meters: Vec<u32>,
    next_channel: u32,
    /// How many client connections were accepted so far.
    pub connections: u32,
    /// How often the full stream list was requested (once per resync).
    pub list_requests: u32,
    /// Every stream volume the engine set: (stream index, raw channels).
    pub volume_requests: Vec<(u32, Vec<u32>)>,
    pub default_requests: Vec<String>,
    /// Close the connection instead of answering the next volume change.
    pub hang_up_on_volume: bool,
    /// Refuse the next volume change the way a real server refuses.
    pub refuse_volume_with: Option<PulseError>,
    /// Refuse to open meters.
    pub refuse_meters: bool,
    outbox: Option<mpsc::UnboundedSender<Out>>,
}

impl World {
    fn push(&self, out: Out) {
        if let Some(outbox) = &self.outbox {
            let _ = outbox.send(out);
        }
    }

    fn event(&self, facility: Facility, change: Change, index: Option<u32>) {
        self.push(Out::Bytes(event_packet(facility, change, index)));
    }
}

fn event_packet(facility: Facility, change: Change, index: Option<u32>) -> Vec<u8> {
    let event = Command::SubscribeEvent(SubscriptionEvent {
        event_facility: facility,
        event_type: change,
        index,
    });
    let mut packet = Vec::new();
    protocol::write_command_message(&mut packet, u32::MAX, &event, VERSION).unwrap();
    packet
}

pub fn cstring(text: &str) -> CString {
    CString::new(text).unwrap()
}

fn stereo(raw: u32) -> ChannelVolume {
    let mut volume = ChannelVolume::empty();
    volume.push(Volume::from_u32_clamped(raw));
    volume.push(Volume::from_u32_clamped(raw));
    volume
}

fn spec() -> SampleSpec {
    SampleSpec {
        format: SampleFormat::S16Le,
        channels: 2,
        sample_rate: 48_000,
    }
}

/// A sink the way a sound card shows up; its monitor source is `index + 100`.
pub fn sink(index: u32, name: &str, description: &str) -> SinkInfo {
    SinkInfo {
        index,
        name: cstring(name),
        description: Some(cstring(description)),
        sample_spec: spec(),
        channel_map: ChannelMap::stereo(),
        cvolume: stereo(NORM),
        monitor_source_index: Some(index + 100),
        monitor_source_name: Some(cstring(&format!("{name}.monitor"))),
        base_volume: Volume::from_u32_clamped(NORM),
        ..SinkInfo::default()
    }
}

/// A playing stream of an app, at full volume on the given sink.
pub fn stream(index: u32, app: &str, binary: &str, sink_index: u32) -> SinkInputInfo {
    let mut props = Props::new();
    props.set(Prop::ApplicationName, cstring(app));
    props.set(Prop::ApplicationProcessBinary, cstring(binary));
    props.set(Prop::ApplicationProcessId, cstring("4242"));
    SinkInputInfo {
        index,
        name: cstring("Playback"),
        sink_index,
        sample_spec: spec(),
        channel_map: ChannelMap::stereo(),
        cvolume: stereo(NORM),
        props,
        has_volume: true,
        volume_writable: true,
        ..SinkInputInfo::default()
    }
}

pub struct FakeServer {
    pub socket: PathBuf,
    dir: PathBuf,
    world: Arc<Mutex<World>>,
    accept: JoinHandle<()>,
}

impl Drop for FakeServer {
    fn drop(&mut self) {
        self.accept.abort();
        let _ = std::fs::remove_file(&self.socket);
        let _ = std::fs::remove_dir(&self.dir);
    }
}

impl FakeServer {
    /// A server with one sound card (sink 0, "speakers") as the default output.
    pub fn start() -> Self {
        let mut world = World {
            server_name: "PulseAudio (on PipeWire 1.6.2)".into(),
            default_sink: "speakers".into(),
            ..World::default()
        };
        world
            .sinks
            .insert(0, sink(0, "speakers", "Built-in Speakers"));
        Self::start_with(world)
    }

    pub fn start_with(world: World) -> Self {
        let dir = std::env::temp_dir().join(format!(
            "soundmix-test-{}-{}",
            std::process::id(),
            NEXT_DIR.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        std::fs::set_permissions(&dir, std::fs::Permissions::from_mode(0o700)).unwrap();
        let socket = dir.join("native");
        let listener = UnixListener::bind(&socket).unwrap();

        let world = Arc::new(Mutex::new(world));
        let accept = tokio::spawn(accept_loop(listener, Arc::clone(&world)));
        Self {
            socket,
            dir,
            world,
            accept,
        }
    }

    pub fn world(&self) -> MutexGuard<'_, World> {
        self.world.lock().unwrap()
    }

    // ---- things that happen on the server ------------------------------

    pub fn add_stream(&self, input: SinkInputInfo) {
        let mut world = self.world();
        let index = input.index;
        world.inputs.insert(index, input);
        world.event(Facility::SinkInput, Change::New, Some(index));
    }

    /// Changes a stream and announces it, like any other client would.
    pub fn change_stream(&self, index: u32, change: impl FnOnce(&mut SinkInputInfo)) {
        let mut world = self.world();
        change(world.inputs.get_mut(&index).unwrap());
        world.event(Facility::SinkInput, Change::Changed, Some(index));
    }

    /// Removes a stream. Like a real server, this also kills the meter that
    /// was attached to it.
    pub fn remove_stream(&self, index: u32) {
        let attached: Vec<u32> = {
            let world = self.world();
            world
                .meters
                .iter()
                .filter(|(_, params)| params.direct_on_input_index == Some(index))
                .map(|(&channel, _)| channel)
                .collect()
        };
        for channel in attached {
            self.kill_meter(channel);
        }
        let mut world = self.world();
        world.inputs.remove(&index);
        world.event(Facility::SinkInput, Change::Removed, Some(index));
    }

    pub fn add_sink(&self, info: SinkInfo) {
        let mut world = self.world();
        let index = info.index;
        world.sinks.insert(index, info);
        world.event(Facility::Sink, Change::New, Some(index));
    }

    pub fn change_sink(&self, index: u32, change: impl FnOnce(&mut SinkInfo)) {
        let mut world = self.world();
        change(world.sinks.get_mut(&index).unwrap());
        world.event(Facility::Sink, Change::Changed, Some(index));
    }

    pub fn remove_sink(&self, index: u32) {
        let mut world = self.world();
        world.sinks.remove(&index);
        world.event(Facility::Sink, Change::Removed, Some(index));
    }

    pub fn set_default_sink(&self, name: &str) {
        let mut world = self.world();
        world.default_sink = name.into();
        world.event(Facility::Server, Change::Changed, None);
    }

    /// Sends an event without changing anything.
    pub fn event(&self, facility: Facility, change: Change, index: Option<u32>) {
        self.world().event(facility, change, index);
    }

    /// Sends many events in one write, faster than any client can take them.
    pub fn flood(&self, events: &[(Facility, Change, Option<u32>)]) {
        let mut bytes = Vec::new();
        for &(facility, change, index) in events {
            bytes.extend(event_packet(facility, change, index));
        }
        self.world().push(Out::Bytes(bytes));
    }

    /// Sends one block of peak samples on a meter channel.
    pub fn peak(&self, channel: u32, samples: &[f32]) {
        let chunk: Vec<u8> = samples.iter().flat_map(|s| s.to_le_bytes()).collect();
        let mut packet = Vec::new();
        protocol::write_memblock(&mut packet, channel, &chunk, 0).unwrap();
        self.world().push(Out::Bytes(packet));
    }

    /// The server closes a meter on its own (for example its source vanished).
    pub fn kill_meter(&self, channel: u32) {
        let mut world = self.world();
        world.meters.remove(&channel);
        let mut packet = Vec::new();
        let killed = Command::RecordStreamKilled(channel);
        protocol::write_command_message(&mut packet, u32::MAX, &killed, VERSION).unwrap();
        world.push(Out::Bytes(packet));
    }

    /// Drops the client connection, like a crashing or restarting server.
    pub fn hang_up(&self) {
        let mut world = self.world();
        world.push(Out::HangUp);
        world.meters.clear();
    }

    /// The meter channel that listens to a stream (`Some(index)`) or to the
    /// output's monitor source (`None`).
    pub fn meter_on(&self, input: Option<u32>, monitor_source: u32) -> Option<u32> {
        self.world()
            .meters
            .iter()
            .find(|(_, params)| {
                params.direct_on_input_index == input && params.source_index == Some(monitor_source)
            })
            .map(|(&channel, _)| channel)
    }
}

async fn accept_loop(listener: UnixListener, world: Arc<Mutex<World>>) {
    // One client at a time: a new connection replaces the previous one.
    let mut current: Option<JoinHandle<()>> = None;
    while let Ok((stream, _)) = listener.accept().await {
        if let Some(previous) = current.take() {
            previous.abort();
        }
        let (outbox, outbox_rx) = mpsc::unbounded_channel();
        {
            let mut world = world.lock().unwrap();
            world.connections += 1;
            world.meters.clear();
            world.outbox = Some(outbox.clone());
        }
        current = Some(tokio::spawn(serve(
            stream,
            Arc::clone(&world),
            outbox,
            outbox_rx,
        )));
    }
}

async fn serve(
    stream: UnixStream,
    world: Arc<Mutex<World>>,
    outbox: mpsc::UnboundedSender<Out>,
    mut outbox_rx: mpsc::UnboundedReceiver<Out>,
) {
    let (mut read_half, mut write_half) = stream.into_split();

    let reader = tokio::spawn(async move {
        loop {
            let mut packet = vec![0u8; DESCRIPTOR_SIZE];
            if read_half.read_exact(&mut packet).await.is_err() {
                return;
            }
            let length = u32::from_be_bytes([packet[0], packet[1], packet[2], packet[3]]) as usize;
            packet.resize(DESCRIPTOR_SIZE + length, 0);
            if read_half
                .read_exact(&mut packet[DESCRIPTOR_SIZE..])
                .await
                .is_err()
            {
                return;
            }
            let (seq, command) =
                protocol::read_command_message(&mut Cursor::new(packet.as_slice()), VERSION)
                    .expect("the engine sent a packet the protocol crate cannot read");
            let answers = answer(&mut world.lock().unwrap(), seq, command);
            for out in answers {
                if outbox.send(out).is_err() {
                    return;
                }
            }
        }
    });

    while let Some(out) = outbox_rx.recv().await {
        match out {
            Out::Bytes(bytes) => {
                if write_half.write_all(&bytes).await.is_err() {
                    break;
                }
            }
            Out::HangUp => break,
        }
    }
    reader.abort();
}

fn reply<R: protocol::CommandReply>(seq: u32, body: &R) -> Out {
    let mut packet = Vec::new();
    protocol::write_reply_message(&mut packet, seq, body, VERSION).unwrap();
    Out::Bytes(packet)
}

fn ack(seq: u32) -> Out {
    let mut packet = Vec::new();
    protocol::write_ack_message(&mut packet, seq).unwrap();
    Out::Bytes(packet)
}

fn refuse(seq: u32, error: PulseError) -> Out {
    let mut packet = Vec::new();
    protocol::write_error(&mut packet, seq, &error).unwrap();
    Out::Bytes(packet)
}

fn event(facility: Facility, change: Change, index: Option<u32>) -> Out {
    Out::Bytes(event_packet(facility, change, index))
}

#[allow(clippy::too_many_lines)]
fn answer(world: &mut World, seq: u32, command: Command) -> Vec<Out> {
    match command {
        Command::Auth(_) => vec![reply(
            seq,
            &AuthReply {
                version: VERSION,
                use_memfd: false,
                use_shm: false,
            },
        )],
        Command::SetClientName(_) => vec![reply(seq, &SetClientNameReply { client_id: 1 })],
        Command::Subscribe(_) => vec![ack(seq)],
        Command::GetServerInfo => vec![reply(
            seq,
            &ServerInfo {
                server_name: Some(cstring(&world.server_name)),
                default_sink_name: Some(cstring(&world.default_sink)),
                sample_spec: spec(),
                channel_map: ChannelMap::stereo(),
                ..ServerInfo::default()
            },
        )],
        Command::GetSinkInfoList => {
            let sinks: Vec<SinkInfo> = world.sinks.values().cloned().collect();
            vec![reply(seq, &sinks)]
        }
        Command::GetSinkInfo(query) => match query.index.and_then(|i| world.sinks.get(&i)) {
            Some(sink) => vec![reply(seq, sink)],
            None => vec![refuse(seq, PulseError::NoEntity)],
        },
        Command::GetSinkInputInfoList => {
            world.list_requests += 1;
            let inputs: Vec<SinkInputInfo> = world.inputs.values().cloned().collect();
            vec![reply(seq, &inputs)]
        }
        Command::GetSinkInputInfo(index) => match world.inputs.get(&index) {
            Some(input) => vec![reply(seq, input)],
            None => vec![refuse(seq, PulseError::NoEntity)],
        },
        Command::SetSinkInputVolume(params) => {
            if std::mem::take(&mut world.hang_up_on_volume) {
                return vec![Out::HangUp];
            }
            if let Some(error) = world.refuse_volume_with.take() {
                return vec![refuse(seq, error)];
            }
            let raw: Vec<u32> = params
                .volume
                .channels()
                .iter()
                .map(Volume::as_u32)
                .collect();
            world.volume_requests.push((params.index, raw));
            match world.inputs.get_mut(&params.index) {
                Some(input) => {
                    input.cvolume = params.volume;
                    vec![
                        ack(seq),
                        event(Facility::SinkInput, Change::Changed, Some(params.index)),
                    ]
                }
                None => vec![refuse(seq, PulseError::NoEntity)],
            }
        }
        Command::SetSinkInputMute(params) => match world.inputs.get_mut(&params.index) {
            Some(input) => {
                input.muted = params.mute;
                vec![
                    ack(seq),
                    event(Facility::SinkInput, Change::Changed, Some(params.index)),
                ]
            }
            None => vec![refuse(seq, PulseError::NoEntity)],
        },
        Command::SetSinkVolume(params) => {
            match params.device_index.and_then(|i| world.sinks.get_mut(&i)) {
                Some(sink) => {
                    sink.cvolume = params.volume;
                    vec![
                        ack(seq),
                        event(Facility::Sink, Change::Changed, params.device_index),
                    ]
                }
                None => vec![refuse(seq, PulseError::NoEntity)],
            }
        }
        Command::SetSinkMute(params) => {
            match params.device_index.and_then(|i| world.sinks.get_mut(&i)) {
                Some(sink) => {
                    sink.muted = params.mute;
                    vec![
                        ack(seq),
                        event(Facility::Sink, Change::Changed, params.device_index),
                    ]
                }
                None => vec![refuse(seq, PulseError::NoEntity)],
            }
        }
        Command::SetDefaultSink(name) => {
            let name = name.to_string_lossy().into_owned();
            world.default_requests.push(name.clone());
            world.default_sink = name;
            vec![ack(seq), event(Facility::Server, Change::Changed, None)]
        }
        Command::CreateRecordStream(params) => {
            let known_source = world
                .sinks
                .values()
                .any(|sink| sink.monitor_source_index == params.source_index);
            let known_input = params
                .direct_on_input_index
                .is_none_or(|index| world.inputs.contains_key(&index));
            if world.refuse_meters || !known_source || !known_input {
                return vec![refuse(seq, PulseError::NoEntity)];
            }
            let channel = world.next_channel;
            world.next_channel += 1;
            let created = CreateRecordStreamReply {
                channel,
                stream_index: 500 + channel,
                sample_spec: params.sample_spec,
                channel_map: params.channel_map,
                buffer_attr: params.buffer_attr,
                ..CreateRecordStreamReply::default()
            };
            world.meters.insert(channel, params);
            vec![reply(seq, &created)]
        }
        Command::DeleteRecordStream(channel) => {
            world.closed_meters.push(channel);
            if world.meters.remove(&channel).is_some() {
                vec![ack(seq)]
            } else {
                vec![refuse(seq, PulseError::NoEntity)]
            }
        }
        other => panic!("the engine sent a command it has no business sending: {other:?}"),
    }
}
