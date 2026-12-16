//! An async client for the PulseAudio native protocol.
//!
//! The wire format comes from the pure-Rust `pulseaudio` crate; this module
//! adds the tokio transport: one reader task that routes replies to their
//! callers and turns server pushes into [`Incoming`] messages.

use std::{
    collections::HashMap,
    ffi::CString,
    io::Cursor,
    path::{Path, PathBuf},
    sync::{
        Arc, Mutex, PoisonError,
        atomic::{AtomicBool, AtomicU16, AtomicU32, Ordering},
    },
    time::Duration,
};

use pulseaudio::protocol::{
    self, AuthParams, AuthReply, Command, CommandReply, CommandTag, DESCRIPTOR_SIZE, Prop, Props,
    PulseError, SetClientNameReply, SubscriptionEvent, TagStructRead, TagStructReader,
};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt, BufReader},
    net::{UnixStream, unix::OwnedReadHalf, unix::OwnedWriteHalf},
    sync::{Notify, mpsc, oneshot},
    task::JoinHandle,
};

/// Channel number the protocol uses for control packets.
const CONTROL_CHANNEL: u32 = u32::MAX;
/// Largest packet we are willing to buffer. Real replies are a few kilobytes.
const MAX_PACKET_BYTES: usize = 8 * 1024 * 1024;
/// The largest cookie file PulseAudio ever writes is 256 bytes.
const MAX_COOKIE_BYTES: u64 = 4096;
const REQUEST_TIMEOUT: Duration = Duration::from_secs(5);
const EVENT_QUEUE: usize = 512;

#[derive(Debug, thiserror::Error)]
pub enum ConnError {
    #[error("no audio server socket found")]
    NoSocket,
    #[error("audio server I/O failed: {0}")]
    Io(#[from] std::io::Error),
    #[error("audio server protocol error: {0}")]
    Protocol(#[from] protocol::ProtocolError),
    #[error("audio server refused the request: {0:?}")]
    Server(PulseError),
    #[error("audio server did not answer in time")]
    Timeout,
    #[error("audio server connection closed")]
    Closed,
}

/// Something the server pushed to us.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Incoming {
    Event(SubscriptionEvent),
    /// A record stream (meter) was removed by the server.
    RecordStreamGone(u32),
}

type ReplySender = oneshot::Sender<Result<Vec<u8>, PulseError>>;

#[derive(Debug, Default)]
struct Shared {
    pending: Mutex<HashMap<u32, ReplySender>>,
    /// Loudest sample seen per record channel since the last [`Conn::take_peaks`].
    peaks: Mutex<HashMap<u32, f32>>,
    /// Set when events had to be dropped; the owner must resynchronise.
    overflowed: AtomicBool,
    /// Woken when new peak data arrived.
    peaks_ready: Notify,
}

#[derive(Debug)]
pub struct Conn {
    writer: tokio::sync::Mutex<OwnedWriteHalf>,
    shared: Arc<Shared>,
    next_seq: AtomicU32,
    version: Arc<AtomicU16>,
    reader: JoinHandle<()>,
}

impl Drop for Conn {
    fn drop(&mut self) {
        self.reader.abort();
    }
}

impl Conn {
    /// The audio server's socket for this session, if there is one.
    pub fn default_socket() -> Result<PathBuf, ConnError> {
        pulseaudio::socket_path_from_env().ok_or(ConnError::NoSocket)
    }

    /// Connects to an audio server socket, authenticates and names the client.
    pub async fn connect(
        socket: &Path,
        app_name: &str,
        app_id: &str,
        icon_name: &str,
    ) -> Result<(Self, mpsc::Receiver<Incoming>), ConnError> {
        let stream = UnixStream::connect(socket).await?;
        let (read_half, write_half) = stream.into_split();

        let shared = Arc::new(Shared::default());
        let version = Arc::new(AtomicU16::new(protocol::MAX_VERSION));
        let (incoming_tx, incoming_rx) = mpsc::channel(EVENT_QUEUE);
        let reader = tokio::spawn(read_loop(
            read_half,
            Arc::clone(&shared),
            Arc::clone(&version),
            incoming_tx,
        ));

        let conn = Self {
            writer: tokio::sync::Mutex::new(write_half),
            shared,
            next_seq: AtomicU32::new(0),
            version,
            reader,
        };

        let cookie = match pulseaudio::cookie_path_from_env() {
            Some(path) => read_cookie(&path).await,
            None => Vec::new(),
        };
        let auth: AuthReply = conn
            .request(Command::Auth(AuthParams {
                version: protocol::MAX_VERSION,
                supports_shm: false,
                supports_memfd: false,
                cookie,
            }))
            .await?;
        let negotiated = auth.version.min(protocol::MAX_VERSION);
        if negotiated < protocol::MIN_VERSION {
            return Err(ConnError::Protocol(
                protocol::ProtocolError::UnsupportedVersion(negotiated),
            ));
        }
        conn.version.store(negotiated, Ordering::Relaxed);

        let mut props = Props::new();
        for (prop, value) in [
            (Prop::ApplicationName, app_name),
            (Prop::ApplicationId, app_id),
            (Prop::ApplicationIconName, icon_name),
        ] {
            if let Ok(value) = CString::new(value) {
                props.set(prop, value);
            }
        }
        let _: SetClientNameReply = conn.request(Command::SetClientName(props)).await?;

        Ok((conn, incoming_rx))
    }

    /// Sends a command and decodes its reply.
    pub async fn request<R: CommandReply>(&self, command: Command) -> Result<R, ConnError> {
        let payload = self.roundtrip(&command).await?;
        let version = self.version.load(Ordering::Relaxed);
        let mut cursor = Cursor::new(payload.as_slice());
        let mut reader = TagStructReader::new(&mut cursor, version);
        Ok(R::read(&mut reader, version)?)
    }

    /// Sends a command whose reply carries no data.
    pub async fn ack(&self, command: Command) -> Result<(), ConnError> {
        self.roundtrip(&command).await.map(drop)
    }

    async fn roundtrip(&self, command: &Command) -> Result<Vec<u8>, ConnError> {
        let seq = self.next_seq.fetch_add(1, Ordering::Relaxed);
        let mut packet = Vec::with_capacity(256);
        protocol::write_command_message(
            &mut packet,
            seq,
            command,
            self.version.load(Ordering::Relaxed),
        )?;

        let (tx, rx) = oneshot::channel();
        lock(&self.shared.pending).insert(seq, tx);

        let outcome = tokio::time::timeout(REQUEST_TIMEOUT, async {
            self.writer.lock().await.write_all(&packet).await?;
            rx.await.map_err(|_| ConnError::Closed)
        })
        .await;

        match outcome {
            Ok(Ok(Ok(payload))) => Ok(payload),
            Ok(Ok(Err(server))) => Err(ConnError::Server(server)),
            Ok(Err(e)) => {
                lock(&self.shared.pending).remove(&seq);
                Err(e)
            }
            Err(_) => {
                lock(&self.shared.pending).remove(&seq);
                Err(ConnError::Timeout)
            }
        }
    }

    /// Returns and resets the loudest sample seen on each record channel.
    pub fn take_peaks(&self) -> HashMap<u32, f32> {
        std::mem::take(&mut *lock(&self.shared.peaks))
    }

    /// Forgets buffered peak data of a channel that is being closed.
    pub fn forget_peaks(&self, channel: u32) {
        lock(&self.shared.peaks).remove(&channel);
    }

    /// Completes when peak data is waiting in [`Conn::take_peaks`].
    pub async fn peaks_ready(&self) {
        self.shared.peaks_ready.notified().await;
    }

    /// True (once) if pushed events were dropped because the owner fell behind.
    pub fn take_overflow(&self) -> bool {
        self.shared.overflowed.swap(false, Ordering::Relaxed)
    }
}

/// Reads the authentication cookie. The content is a secret: it is never logged.
async fn read_cookie(path: &Path) -> Vec<u8> {
    let Ok(file) = tokio::fs::File::open(path).await else {
        return Vec::new();
    };
    let mut cookie = Vec::new();
    match file.take(MAX_COOKIE_BYTES).read_to_end(&mut cookie).await {
        Ok(_) => cookie,
        Err(_) => Vec::new(),
    }
}

fn lock<T>(mutex: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Read buffer for the audio server's socket. Meter packets are tiny (a
/// 20-byte header and 16 bytes of peaks) and come hundreds of times a
/// second; reading them through a buffer takes one system call for all the
/// packets that are waiting instead of two per packet.
const READ_BUFFER_BYTES: usize = 16 * 1024;

async fn read_loop(
    socket: OwnedReadHalf,
    shared: Arc<Shared>,
    version: Arc<AtomicU16>,
    incoming: mpsc::Sender<Incoming>,
) {
    let mut socket = BufReader::with_capacity(READ_BUFFER_BYTES, socket);
    let mut payload = Vec::new();
    let reason = loop {
        let mut header = [0u8; DESCRIPTOR_SIZE];
        if let Err(e) = socket.read_exact(&mut header).await {
            break e.to_string();
        }
        let length = u32::from_be_bytes([header[0], header[1], header[2], header[3]]) as usize;
        let channel = u32::from_be_bytes([header[4], header[5], header[6], header[7]]);
        if length > MAX_PACKET_BYTES {
            break format!("oversized packet ({length} bytes)");
        }
        payload.resize(length, 0);
        if let Err(e) = socket.read_exact(&mut payload).await {
            break e.to_string();
        }

        if channel == CONTROL_CHANNEL {
            let version = version.load(Ordering::Relaxed);
            if let Err(e) = handle_control(&payload, version, &shared, &incoming) {
                tracing::debug!(error = %e, "ignoring undecodable control packet");
            }
        } else if let Some(peak) = peak_of(&payload) {
            let mut peaks = lock(&shared.peaks);
            let slot = peaks.entry(channel).or_insert(0.0);
            *slot = slot.max(peak);
            drop(peaks);
            shared.peaks_ready.notify_one();
        }
    };
    tracing::debug!(%reason, "audio server reader stopped");
    // Dropping the senders wakes every pending request with `Closed`.
    lock(&shared.pending).clear();
}

fn handle_control(
    payload: &[u8],
    version: u16,
    shared: &Shared,
    incoming: &mpsc::Sender<Incoming>,
) -> Result<(), protocol::ProtocolError> {
    let mut cursor = Cursor::new(payload);
    let (tag, seq, pushed) = {
        let mut reader = TagStructReader::new(&mut cursor, version);
        let tag: CommandTag = reader.read_enum()?;
        let seq = reader.read_u32()?;
        let pushed = match tag {
            CommandTag::Error => {
                let error: PulseError = reader.read_enum()?;
                if let Some(tx) = lock(&shared.pending).remove(&seq) {
                    let _ = tx.send(Err(error));
                }
                None
            }
            CommandTag::SubscribeEvent => Some(Incoming::Event(SubscriptionEvent::read(
                &mut reader,
                version,
            )?)),
            CommandTag::RecordStreamKilled => Some(Incoming::RecordStreamGone(reader.read_u32()?)),
            _ => None,
        };
        (tag, seq, pushed)
    };

    if tag == CommandTag::Reply {
        // Whatever follows the header is the reply body, decoded by the caller.
        let start = usize::try_from(cursor.position()).unwrap_or(payload.len());
        let body = payload.get(start..).unwrap_or_default().to_vec();
        if let Some(tx) = lock(&shared.pending).remove(&seq) {
            let _ = tx.send(Ok(body));
        }
    }
    let Some(pushed) = pushed else {
        return Ok(());
    };

    // Never block the reader: replies must keep flowing even if the owner is
    // busy. A dropped event is repaired by a full resynchronisation.
    if incoming.try_send(pushed).is_err() {
        shared.overflowed.store(true, Ordering::Relaxed);
    }
    Ok(())
}

/// Loudest absolute sample in a block of little-endian `f32` samples, in
/// `0.0..=1.0`. `None` if the block holds no complete sample.
fn peak_of(block: &[u8]) -> Option<f32> {
    block
        .as_chunks::<4>()
        .0
        .iter()
        .map(|sample| f32::from_le_bytes(*sample).abs())
        .filter(|s| s.is_finite())
        .reduce(f32::max)
        .map(|peak| peak.min(1.0))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn block(samples: &[f32]) -> Vec<u8> {
        samples.iter().flat_map(|s| s.to_le_bytes()).collect()
    }

    #[test]
    fn peak_is_loudest_absolute_sample() {
        assert_eq!(peak_of(&block(&[0.1, -0.7, 0.3])), Some(0.7));
    }

    #[test]
    fn peak_is_clamped_and_ignores_garbage() {
        assert_eq!(peak_of(&block(&[4.0])), Some(1.0));
        assert_eq!(
            peak_of(&block(&[f32::NAN, 0.25, f32::INFINITY])),
            Some(0.25)
        );
        assert_eq!(peak_of(&[1, 2, 3]), None);
        assert_eq!(peak_of(&[]), None);
    }

    #[test]
    fn reply_is_routed_to_its_caller() {
        let shared = Shared::default();
        let (tx, mut rx) = oneshot::channel();
        lock(&shared.pending).insert(7, tx);
        let (incoming, _keep) = mpsc::channel(1);

        let mut packet = Vec::new();
        protocol::write_ack_message(&mut packet, 7).unwrap_or_else(|_| unreachable!());
        let result = handle_control(
            &packet[DESCRIPTOR_SIZE..],
            protocol::MAX_VERSION,
            &shared,
            &incoming,
        );

        assert!(result.is_ok());
        assert_eq!(rx.try_recv().ok(), Some(Ok(Vec::new())));
    }

    #[test]
    fn server_error_is_routed_to_its_caller() {
        let shared = Shared::default();
        let (tx, mut rx) = oneshot::channel();
        lock(&shared.pending).insert(3, tx);
        let (incoming, _keep) = mpsc::channel(1);

        let mut packet = Vec::new();
        protocol::write_error(&mut packet, 3, &PulseError::NoEntity)
            .unwrap_or_else(|_| unreachable!());
        let result = handle_control(
            &packet[DESCRIPTOR_SIZE..],
            protocol::MAX_VERSION,
            &shared,
            &incoming,
        );

        assert!(result.is_ok());
        assert_eq!(rx.try_recv().ok(), Some(Err(PulseError::NoEntity)));
    }

    #[test]
    fn truncated_packets_are_errors_not_panics() {
        let shared = Shared::default();
        let (incoming, _keep) = mpsc::channel(1);
        for bytes in [&[][..], &[0xff][..], &[b'L', 0, 0][..]] {
            assert!(handle_control(bytes, protocol::MAX_VERSION, &shared, &incoming).is_err());
        }
    }

    #[test]
    fn dropped_events_raise_the_overflow_flag() {
        let shared = Shared::default();
        let (incoming, _keep) = mpsc::channel(1);
        let event = Command::SubscribeEvent(SubscriptionEvent {
            event_facility: protocol::SubscriptionEventFacility::SinkInput,
            event_type: protocol::SubscriptionEventType::New,
            index: Some(1),
        });
        let mut packet = Vec::new();
        protocol::write_command_message(&mut packet, u32::MAX, &event, protocol::MAX_VERSION)
            .unwrap_or_else(|_| unreachable!());

        for _ in 0..2 {
            let _ = handle_control(
                &packet[DESCRIPTOR_SIZE..],
                protocol::MAX_VERSION,
                &shared,
                &incoming,
            );
        }
        assert!(shared.overflowed.load(Ordering::Relaxed));
    }
}
