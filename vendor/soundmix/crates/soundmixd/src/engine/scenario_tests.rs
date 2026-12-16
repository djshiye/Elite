//! The engine's state machine, driven end to end against a scripted audio
//! server: connect, resync, moves, default output changes, meters and loss
//! of the connection in the middle of a request.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use std::time::Duration;

use pulseaudio::protocol::Prop;
use tokio::{task::JoinHandle, time::timeout};

use super::{
    fake_server::{FakeServer, NORM, cstring, sink, stream},
    *,
};

const PATIENCE: Duration = Duration::from_secs(5);

struct Rig {
    server: FakeServer,
    cmds: mpsc::Sender<Cmd>,
    events: mpsc::Receiver<Event>,
    /// Every `MeterStreams` list the engine reported, in order. They are
    /// kept apart from the other events: the meter tests check them here,
    /// and the other tests read what a mixer shows without stepping over them.
    meter_lists: Vec<Vec<u32>>,
    engine: JoinHandle<()>,
}

impl Rig {
    fn start(server: FakeServer) -> Self {
        let (cmds, cmds_rx) = mpsc::channel(16);
        let (events_tx, events) = mpsc::channel(256);
        let engine = Engine::for_test(server.socket.clone(), cmds_rx, events_tx);
        Self {
            server,
            cmds,
            events,
            meter_lists: Vec::new(),
            engine: tokio::spawn(engine.run()),
        }
    }

    /// A connected engine with Firefox playing as stream 3 (id 4).
    async fn with_firefox() -> Self {
        let server = FakeServer::start();
        server
            .world()
            .inputs
            .insert(3, stream(3, "Firefox", "firefox", 0));
        let mut rig = Self::start(server);
        rig.until("Firefox is listed", |event| {
            matches!(event, Event::StreamAdded(s) if s.id == 4).then_some(())
        })
        .await;
        rig
    }

    /// The next event that is not a `MeterStreams` list; those are put aside.
    async fn recv(&mut self) -> Option<Event> {
        loop {
            match self.events.recv().await {
                Some(Event::MeterStreams(open)) => self.meter_lists.push(open),
                other => return other,
            }
        }
    }

    async fn next(&mut self) -> Event {
        timeout(PATIENCE, self.recv())
            .await
            .expect("the engine reported nothing in time")
            .expect("the engine stopped")
    }

    /// Waits until the engine's latest `MeterStreams` list is this one.
    async fn meter_list_is(&mut self, expected: &[u32]) {
        let deadline = Instant::now() + PATIENCE;
        while self.meter_lists.last().map(Vec::as_slice) != Some(expected) {
            let Ok(received) = tokio::time::timeout_at(deadline, self.events.recv()).await else {
                panic!(
                    "the meter list never became {expected:?}; reported so far: {:?}",
                    self.meter_lists
                );
            };
            match received {
                Some(Event::MeterStreams(open)) => self.meter_lists.push(open),
                Some(_) => {}
                None => panic!("the engine stopped"),
            }
        }
    }

    /// Skips events until one is picked.
    async fn until<T>(&mut self, what: &str, pick: impl Fn(&Event) -> Option<T>) -> T {
        let mut skipped = Vec::new();
        loop {
            let Ok(received) = timeout(PATIENCE, self.recv()).await else {
                panic!("never happened: {what}. Saw instead: {skipped:#?}");
            };
            let event = received.unwrap_or_else(|| panic!("the engine stopped before: {what}"));
            match pick(&event) {
                Some(picked) => return picked,
                None => skipped.push(event),
            }
        }
    }

    /// Everything the engine reports within the given time.
    async fn collect(&mut self, during: Duration) -> Vec<Event> {
        let mut seen = Vec::new();
        let deadline = Instant::now() + during;
        while let Ok(Some(event)) = tokio::time::timeout_at(deadline, self.recv()).await {
            seen.push(event);
        }
        seen
    }

    async fn ask<T>(&self, make: impl FnOnce(oneshot::Sender<T>) -> Cmd) -> T {
        let (reply, answer) = oneshot::channel();
        self.cmds.send(make(reply)).await.expect("engine stopped");
        timeout(PATIENCE, answer)
            .await
            .expect("the engine did not answer in time")
            .expect("the engine dropped the request")
    }

    async fn streams(&self) -> Vec<StreamInfo> {
        self.ask(Cmd::Streams).await
    }

    async fn outputs(&self) -> Vec<OutputInfo> {
        self.ask(Cmd::Outputs).await
    }

    async fn set_app_volume(&self, app_key: &str, volume: f64) -> Result<(), EngineError> {
        let app_key = app_key.to_owned();
        self.ask(move |reply| Cmd::SetAppVolume {
            app_key,
            volume,
            reply,
        })
        .await
    }

    async fn metering(&self, on: bool) {
        self.cmds.send(Cmd::SetMetering(on)).await.unwrap();
    }

    /// Waits until the server sees exactly these meters: `(stream, monitor source)`.
    async fn meters_are(&self, expected: &[(Option<u32>, u32)]) {
        let mut expected = expected.to_vec();
        expected.sort_unstable();
        let read = || {
            let mut open: Vec<(Option<u32>, u32)> = self
                .server
                .world()
                .meters
                .values()
                .map(|m| (m.direct_on_input_index, m.source_index.unwrap()))
                .collect();
            open.sort_unstable();
            open
        };
        for _ in 0..1000 {
            if read() == expected {
                return;
            }
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        panic!("meters never became {expected:?}, they are {:?}", read());
    }
}

impl Drop for Rig {
    fn drop(&mut self) {
        self.engine.abort();
    }
}

fn close(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-6
}

// ---- connect ------------------------------------------------------------

#[tokio::test]
async fn first_connection_reports_what_is_there() {
    let server = FakeServer::start();
    server
        .world()
        .inputs
        .insert(3, stream(3, "Firefox", "firefox", 0));
    let mut rig = Rig::start(server);

    let Event::OutputChanged(output) = rig.next().await else {
        panic!("the default output comes first");
    };
    assert_eq!(output.name, "speakers");
    assert_eq!(output.description, "Built-in Speakers");
    assert!(output.is_default);
    assert!(close(output.volume, 1.0));
    assert_eq!(rig.next().await, Event::OutputsChanged);

    let Event::StreamAdded(firefox) = rig.next().await else {
        panic!("then the streams");
    };
    assert_eq!(firefox.id, 4, "ids are the server index plus one");
    assert_eq!(firefox.app_name, "Firefox");
    assert_eq!(firefox.app_key, "firefox");
    assert_eq!(firefox.title, "Playback");
    assert_eq!(firefox.pid, 4242);
    assert!(firefox.active && !firefox.muted);
    assert!(close(firefox.volume, 1.0));

    assert_eq!(rig.ask(Cmd::Backend).await, "pipewire");
    assert_eq!(rig.streams().await, vec![firefox]);
    assert_eq!(rig.outputs().await, vec![output]);
    assert!(
        rig.server.world().meters.is_empty(),
        "nobody watches, so nothing is metered"
    );
}

#[tokio::test]
async fn plain_pulseaudio_is_recognised() {
    let server = FakeServer::start();
    server.world().server_name = "pulseaudio".into();
    let mut rig = Rig::start(server);
    rig.until("connected", |e| (*e == Event::OutputsChanged).then_some(()))
        .await;
    assert_eq!(rig.ask(Cmd::Backend).await, "pulseaudio");
}

#[tokio::test]
async fn a_server_that_starts_later_is_picked_up() {
    let server = FakeServer::start();
    let parked = server.socket.with_extension("off");
    std::fs::rename(&server.socket, &parked).unwrap();
    let mut rig = Rig::start(server);

    assert_eq!(rig.ask(Cmd::Backend).await, "");
    assert_eq!(rig.streams().await, vec![]);
    assert_eq!(
        rig.ask(|reply| Cmd::SetOutputVolume { volume: 0.5, reply })
            .await,
        Err(EngineError::Unavailable)
    );

    std::fs::rename(&parked, &rig.server.socket).unwrap();
    rig.until("connected", |e| (*e == Event::OutputsChanged).then_some(()))
        .await;
    assert_eq!(rig.ask(Cmd::Backend).await, "pipewire");
}

#[tokio::test]
async fn the_engine_stops_when_its_owner_does() {
    let mut rig = Rig::with_firefox().await;
    // Hang up the command channel, as the D-Bus side does at shutdown.
    let (unused, _) = mpsc::channel(1);
    drop(std::mem::replace(&mut rig.cmds, unused));
    timeout(PATIENCE, &mut rig.engine)
        .await
        .expect("the engine keeps running without an owner")
        .unwrap();
}

// ---- streams ------------------------------------------------------------

#[tokio::test]
async fn streams_come_change_and_go() {
    let mut rig = Rig::with_firefox().await;

    let mut spotify = stream(7, "spotify", "spotify", 0);
    spotify.corked = true;
    rig.server.add_stream(spotify);
    let Event::StreamAdded(added) = rig.next().await else {
        panic!("a new stream is announced");
    };
    assert_eq!((added.id, added.active), (8, false));

    rig.server.change_stream(7, |s| {
        s.corked = false;
        s.name = cstring("Daft Punk\u{7} - Around the World");
    });
    let Event::StreamChanged(changed) = rig.next().await else {
        panic!("a change is announced with the full record");
    };
    assert!(changed.active);
    assert_eq!(
        changed.title, "Daft Punk - Around the World",
        "control characters are stripped"
    );

    // An event that changes nothing we expose is not passed on.
    rig.server.change_stream(7, |s| s.buffer_latency = 12_345);
    rig.server.remove_stream(7);
    assert_eq!(rig.next().await, Event::StreamRemoved(8));
    assert_eq!(rig.streams().await.len(), 1);
}

#[tokio::test]
async fn notification_sounds_are_not_listed() {
    let mut rig = Rig::with_firefox().await;

    let mut bell = stream(5, "GNOME Shell", "gnome-shell", 0);
    bell.props.set(Prop::MediaRole, cstring("event"));
    rig.server.add_stream(bell);
    rig.server.add_stream(stream(6, "mpv", "mpv", 0));

    let Event::StreamAdded(added) = rig.next().await else {
        panic!("only the player is announced");
    };
    assert_eq!(added.id, 7);
    assert_eq!(rig.streams().await.len(), 2);
}

#[tokio::test]
async fn a_stream_that_vanishes_before_we_look_is_no_error() {
    let mut rig = Rig::with_firefox().await;
    // The server says "new stream 9", but it is gone when the engine asks.
    rig.server.event(Facility::SinkInput, Change::New, Some(9));
    rig.server.add_stream(stream(10, "mpv", "mpv", 0));
    assert!(matches!(rig.next().await, Event::StreamAdded(s) if s.id == 11));
    assert_eq!(rig.server.world().connections, 1);
}

// ---- volume and mute ----------------------------------------------------

#[tokio::test]
async fn a_volume_change_keeps_the_balance_and_echoes_back() {
    let server = FakeServer::start();
    let mut tilted = stream(3, "Firefox", "firefox", 0);
    tilted.cvolume = {
        let mut volume = ChannelVolume::empty();
        volume.push(Volume::from_u32_clamped(NORM));
        volume.push(Volume::from_u32_clamped(NORM / 2));
        volume
    };
    server.world().inputs.insert(3, tilted);
    let mut rig = Rig::start(server);
    rig.until("listed", |e| {
        matches!(e, Event::StreamAdded(_)).then_some(())
    })
    .await;

    let set = rig
        .ask(|reply| Cmd::SetVolume {
            id: 4,
            volume: 0.5,
            reply,
        })
        .await;
    assert_eq!(set, Ok(()));
    assert_eq!(
        rig.server.world().volume_requests,
        vec![(3, vec![NORM / 2, NORM / 4])]
    );

    // The caller hears its own change back, like every other client.
    let Event::StreamChanged(echo) = rig.next().await else {
        panic!("the change echoes back");
    };
    assert!(close(echo.volume, 0.5));

    assert_eq!(
        rig.ask(|reply| Cmd::SetMute {
            id: 4,
            muted: true,
            reply
        })
        .await,
        Ok(())
    );
    assert!(matches!(rig.next().await, Event::StreamChanged(s) if s.muted));
}

#[tokio::test]
async fn app_volume_reaches_every_stream_that_allows_it() {
    let server = FakeServer::start();
    let mut fixed = stream(2, "Spotify", "spotify", 0);
    fixed.volume_writable = false;
    server
        .world()
        .inputs
        .insert(1, stream(1, "Spotify", "spotify", 0));
    server.world().inputs.insert(2, fixed);
    server
        .world()
        .inputs
        .insert(3, stream(3, "Firefox", "firefox", 0));
    let mut rig = Rig::start(server);
    rig.until("all listed", |e| {
        matches!(e, Event::StreamAdded(s) if s.id == 4).then_some(())
    })
    .await;

    // One of the two Spotify streams has a fixed volume: the other one is
    // changed and the call succeeds.
    assert_eq!(rig.set_app_volume("spotify", 0.25).await, Ok(()));
    assert_eq!(
        rig.server.world().volume_requests,
        vec![(1, vec![NORM / 4, NORM / 4])]
    );

    // If no stream of the app can be changed, the caller is told.
    rig.server.change_stream(1, |s| s.volume_writable = false);
    rig.server.add_stream(stream(20, "marker", "marker", 0));
    rig.until("the engine caught up", |e| {
        matches!(e, Event::StreamAdded(s) if s.id == 21).then_some(())
    })
    .await;
    assert_eq!(
        rig.set_app_volume("spotify", 0.5).await,
        Err(EngineError::NotSupported)
    );
    assert_eq!(
        rig.set_app_volume("no-such-app", 0.5).await,
        Err(EngineError::NotFound)
    );
    assert_eq!(rig.server.world().volume_requests.len(), 1);

    let muted = rig
        .ask(|reply| Cmd::SetAppMute {
            app_key: "spotify".into(),
            muted: true,
            reply,
        })
        .await;
    assert_eq!(muted, Ok(()));
    let world = rig.server.world();
    assert!(world.inputs[&1].muted && world.inputs[&2].muted);
    assert!(!world.inputs[&3].muted, "other apps are left alone");
}

#[tokio::test]
async fn unknown_targets_never_reach_the_server() {
    let rig = Rig::with_firefox().await;

    for id in [0, 3, 99, u32::MAX] {
        let set = rig
            .ask(|reply| Cmd::SetVolume {
                id,
                volume: 0.1,
                reply,
            })
            .await;
        assert_eq!(set, Err(EngineError::NotFound), "id {id}");
    }
    let set = rig
        .ask(|reply| Cmd::SetDefaultOutput {
            name: cstring("not-an-output"),
            reply,
        })
        .await;
    assert_eq!(set, Err(EngineError::NotFound));

    let world = rig.server.world();
    assert_eq!(world.volume_requests, vec![]);
    assert_eq!(world.default_requests, Vec::<String>::new());
}

#[tokio::test]
async fn a_refusal_from_the_server_is_reported_and_survived() {
    let rig = Rig::with_firefox().await;
    rig.server.world().refuse_volume_with = Some(PulseError::AccessDenied);

    let set = rig
        .ask(|reply| Cmd::SetVolume {
            id: 4,
            volume: 0.3,
            reply,
        })
        .await;
    assert!(matches!(set, Err(EngineError::Failed(_))), "{set:?}");

    assert_eq!(rig.streams().await.len(), 1);
    assert_eq!(rig.server.world().connections, 1, "no reconnect");
}

#[tokio::test]
async fn a_stream_that_ends_while_its_volume_is_set_is_not_found() {
    let rig = Rig::with_firefox().await;
    // Gone on the server, but the engine has not heard yet.
    rig.server.world().inputs.remove(&3);
    let set = rig
        .ask(|reply| Cmd::SetVolume {
            id: 4,
            volume: 0.3,
            reply,
        })
        .await;
    assert_eq!(set, Err(EngineError::NotFound));
    assert_eq!(rig.server.world().connections, 1);
}

#[tokio::test]
async fn one_refused_stream_does_not_stop_the_rest_of_the_app() {
    let server = FakeServer::start();
    for index in [1, 2, 3] {
        server
            .world()
            .inputs
            .insert(index, stream(index, "Spotify", "spotify", 0));
    }
    let mut rig = Rig::start(server);
    rig.until("all listed", |e| {
        matches!(e, Event::StreamAdded(s) if s.id == 4).then_some(())
    })
    .await;

    // The server refuses the first stream; the other two are still set.
    rig.server.world().refuse_volume_with = Some(PulseError::AccessDenied);
    let set = rig
        .ask(|reply| Cmd::SetAppVolume {
            app_key: "spotify".into(),
            volume: 0.5,
            reply,
        })
        .await;
    assert_eq!(set, Ok(()));
    let changed: Vec<u32> = rig
        .server
        .world()
        .volume_requests
        .iter()
        .map(|(index, _)| *index)
        .collect();
    assert_eq!(changed, vec![2, 3]);
}

// ---- outputs ------------------------------------------------------------

#[tokio::test]
async fn output_volume_and_mute_go_to_the_default_output() {
    let mut rig = Rig::with_firefox().await;
    rig.server.add_sink(sink(1, "hdmi", "Living Room TV"));
    assert_eq!(rig.next().await, Event::OutputsChanged);

    assert_eq!(
        rig.ask(|reply| Cmd::SetOutputVolume { volume: 0.5, reply })
            .await,
        Ok(())
    );
    let Event::OutputChanged(output) = rig.next().await else {
        panic!("the default output reports its new volume");
    };
    assert!(close(output.volume, 0.5));
    assert_eq!(rig.next().await, Event::OutputsChanged);

    assert_eq!(
        rig.ask(|reply| Cmd::SetOutputMute { muted: true, reply })
            .await,
        Ok(())
    );
    assert!(matches!(rig.next().await, Event::OutputChanged(o) if o.muted));
    assert_eq!(rig.next().await, Event::OutputsChanged);

    let world = rig.server.world();
    assert!(world.sinks[&0].muted);
    assert!(!world.sinks[&1].muted, "the other output is left alone");
}

#[tokio::test]
async fn changes_to_other_outputs_are_announced_too() {
    let mut rig = Rig::with_firefox().await;

    rig.server.add_sink(sink(1, "hdmi", "Living Room TV"));
    assert_eq!(rig.next().await, Event::OutputsChanged);
    let outputs = rig.outputs().await;
    assert_eq!(outputs.len(), 2);
    assert_eq!(outputs[1].icon_name, "video-display");
    assert!(!outputs[1].is_default);

    // A change to an output that is not the default: the list changed, the
    // default output did not.
    rig.server.change_sink(1, |s| s.muted = true);
    assert_eq!(rig.next().await, Event::OutputsChanged);

    rig.server.remove_sink(1);
    assert_eq!(rig.next().await, Event::OutputsChanged);
    assert_eq!(rig.outputs().await.len(), 1);
}

#[tokio::test]
async fn the_default_output_can_change() {
    let mut rig = Rig::with_firefox().await;
    rig.server
        .add_sink(sink(1, "bt-headphones", "Dino's Headphones"));
    assert_eq!(rig.next().await, Event::OutputsChanged);
    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;

    // Someone picks the headphones in GNOME Settings.
    rig.server.set_default_sink("bt-headphones");
    let Event::OutputChanged(output) = rig.next().await else {
        panic!("the new default output is announced");
    };
    assert_eq!(output.name, "bt-headphones");
    assert_eq!(output.icon_name, "audio-headphones");
    assert!(output.is_default);
    assert_eq!(rig.next().await, Event::OutputsChanged);
    // The output meter follows; Firefox still plays on the speakers.
    rig.meters_are(&[(None, 101), (Some(3), 100)]).await;

    // A client picks the speakers again.
    let set = rig
        .ask(|reply| Cmd::SetDefaultOutput {
            name: cstring("speakers"),
            reply,
        })
        .await;
    assert_eq!(set, Ok(()));
    assert!(matches!(rig.next().await, Event::OutputChanged(o) if o.name == "speakers"));
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    assert_eq!(rig.server.world().default_requests, vec!["speakers"]);
}

// ---- resync -------------------------------------------------------------

#[tokio::test]
async fn missed_events_are_repaired_by_a_resync() {
    let mut rig = Rig::with_firefox().await;
    assert_eq!(rig.server.world().list_requests, 1);

    // Behind the engine's back: Firefox stops, mpv starts, and the server
    // sends far more events than the engine's queue holds. The ones that
    // would have told the engine are lost.
    {
        let mut world = rig.server.world();
        world.inputs.remove(&3);
        world.inputs.insert(7, stream(7, "mpv", "mpv", 0));
    }
    let noise = vec![(Facility::SinkInput, Change::Changed, Some(900)); 3000];
    rig.server.flood(&noise);

    let mut removed = false;
    let mut added = false;
    while !(removed && added) {
        match rig.next().await {
            Event::StreamRemoved(4) => removed = true,
            Event::StreamAdded(s) if s.id == 8 => added = true,
            other => panic!("unexpected {other:?}"),
        }
    }
    assert!(rig.server.world().list_requests >= 2, "a full reload ran");
    assert_eq!(rig.server.world().connections, 1, "without reconnecting");
    assert_eq!(rig.streams().await.len(), 1);
}

// ---- meters -------------------------------------------------------------

#[tokio::test]
async fn meters_exist_only_for_what_plays_and_only_while_watched() {
    let mut rig = Rig::with_firefox().await;
    let mut paused = stream(5, "mpv", "mpv", 0);
    paused.corked = true;
    rig.server.add_stream(paused);
    rig.next().await;

    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    {
        let world = rig.server.world();
        for meter in world.meters.values() {
            assert!(
                meter.flags.peak_detect,
                "the server does the peak detection"
            );
            assert_eq!(meter.sample_spec.channels, 1);
        }
    }

    rig.server.change_stream(5, |s| s.corked = false);
    rig.meters_are(&[(None, 100), (Some(3), 100), (Some(5), 100)])
        .await;

    rig.server.change_stream(3, |s| s.corked = true);
    rig.meters_are(&[(None, 100), (Some(5), 100)]).await;

    // The server kills the meter of a stream that ends. Nothing is reopened.
    rig.server.remove_stream(5);
    rig.meters_are(&[(None, 100)]).await;

    rig.metering(false).await;
    rig.meters_are(&[]).await;
    assert_eq!(rig.server.world().connections, 1);
}

/// The index the scripted server gives the meter on this stream (or on the
/// output for `None`): what a desktop would see among its recording streams.
fn server_index(rig: &Rig, input: Option<u32>, monitor_source: u32) -> u32 {
    500 + rig.server.meter_on(input, monitor_source).unwrap()
}

#[tokio::test]
async fn the_open_meters_are_published_by_their_server_index() {
    let mut rig = Rig::with_firefox().await;
    assert!(
        rig.meter_lists.is_empty(),
        "nothing to report before anyone watches"
    );

    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    let mut both = vec![
        server_index(&rig, None, 100),
        server_index(&rig, Some(3), 100),
    ];
    both.sort_unstable();
    rig.meter_list_is(&both).await;
    assert_eq!(
        rig.meter_lists.len(),
        1,
        "one report for both, not one each"
    );

    // The server ends Firefox's meter with the stream: the list follows.
    let output_only = [server_index(&rig, None, 100)];
    rig.server.remove_stream(3);
    rig.meter_list_is(&output_only).await;

    // Nobody watches any more: the list is empty again.
    rig.metering(false).await;
    rig.meter_list_is(&[]).await;

    // Unchanged state is not reported again.
    let reports = rig.meter_lists.len();
    rig.metering(false).await;
    rig.server.add_stream(stream(8, "mpv", "mpv", 0));
    rig.until("mpv is listed", |event| {
        matches!(event, Event::StreamAdded(_)).then_some(())
    })
    .await;
    assert_eq!(rig.meter_lists.len(), reports);
}

#[tokio::test]
async fn the_meter_list_empties_when_the_audio_server_goes_away() {
    let mut rig = Rig::with_firefox().await;
    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    rig.server.hang_up();
    rig.meter_list_is(&[]).await;
    assert!(
        rig.meter_lists.len() >= 2,
        "the open meters were reported first"
    );
}

#[tokio::test]
async fn a_stream_that_moves_takes_its_meter_along() {
    let mut rig = Rig::with_firefox().await;
    rig.server
        .add_sink(sink(1, "bt-headphones", "Dino's Headphones"));
    rig.next().await;
    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    let old = rig.server.meter_on(Some(3), 100).unwrap();
    let output = rig.server.meter_on(None, 100).unwrap();

    // Firefox is moved to the headphones (GNOME Settings, pavucontrol, ...).
    rig.server.change_stream(3, |s| s.sink_index = 1);
    rig.meters_are(&[(None, 100), (Some(3), 101)]).await;

    assert!(rig.server.world().closed_meters.contains(&old));
    assert_eq!(
        rig.server.meter_on(None, 100),
        Some(output),
        "the output meter is left alone"
    );
    assert!(
        rig.collect(Duration::from_millis(50)).await.is_empty(),
        "a move changes nothing a client can see"
    );
}

#[tokio::test]
async fn a_server_that_refuses_meters_costs_nothing_else() {
    let mut rig = Rig::with_firefox().await;
    rig.server.world().refuse_meters = true;
    rig.metering(true).await;

    rig.server.add_stream(stream(6, "mpv", "mpv", 0));
    assert!(matches!(rig.next().await, Event::StreamAdded(s) if s.id == 7));
    assert!(rig.server.world().meters.is_empty());
    assert_eq!(rig.server.world().connections, 1);
}

#[tokio::test]
async fn levels_carry_the_peaks_and_fall_back_to_zero() {
    let mut rig = Rig::with_firefox().await;
    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    let firefox = rig.server.meter_on(Some(3), 100).unwrap();
    let output = rig.server.meter_on(None, 100).unwrap();

    rig.server.peak(firefox, &[0.1, -0.6, 0.3]);
    rig.server.peak(output, &[0.25, f32::NAN]);
    let mut seen: HashMap<u32, f64> = HashMap::new();
    while seen.len() < 2 {
        let Event::Levels(levels) = rig.next().await else {
            panic!("only levels are expected");
        };
        seen.extend(levels);
    }
    assert!(close(seen[&0], 0.25), "id 0 is the output: {seen:?}");
    assert!(close(seen[&4], 0.6), "the loudest sample counts: {seen:?}");

    // Silence is reported once, then not repeated.
    for _ in 0..5 {
        rig.server.peak(firefox, &[0.0]);
        rig.server.peak(output, &[0.0]);
        tokio::time::sleep(Duration::from_millis(40)).await;
    }
    let quiet = rig.collect(Duration::from_millis(60)).await;
    let zeros: Vec<&(u32, f64)> = quiet
        .iter()
        .flat_map(|event| match event {
            Event::Levels(levels) => levels.iter(),
            other => panic!("unexpected {other:?}"),
        })
        .collect();
    assert_eq!(zeros, vec![&(0, 0.0), &(4, 0.0)]);
}

#[tokio::test]
async fn levels_are_capped_at_thirty_a_second() {
    let mut rig = Rig::with_firefox().await;
    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    let firefox = rig.server.meter_on(Some(3), 100).unwrap();

    // 300 packets in 300 ms: ten times more than clients should get.
    let started = Instant::now();
    let mut level = 0.2_f32;
    for _ in 0..300 {
        level = if level > 0.8 { 0.2 } else { level + 0.01 };
        rig.server.peak(firefox, &[level]);
        tokio::time::sleep(Duration::from_millis(1)).await;
    }
    let elapsed = started.elapsed();
    let signals = rig.collect(Duration::from_millis(50)).await.len();

    let ceiling = (elapsed.as_secs_f64() + 0.05) * f64::from(LEVELS_PER_SECOND) + 1.0;
    #[allow(clippy::cast_precision_loss)]
    let signals = signals as f64;
    assert!(signals <= ceiling, "{signals} signals in {elapsed:?}");
    assert!(signals >= 3.0, "meters must still move: {signals}");
}

#[tokio::test]
async fn a_meter_that_dies_does_not_freeze_at_its_last_level() {
    let mut rig = Rig::with_firefox().await;
    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    let firefox = rig.server.meter_on(Some(3), 100).unwrap();

    rig.server.peak(firefox, &[0.7]);
    assert!(matches!(rig.next().await, Event::Levels(l) if l.len() == 1 && l[0].0 == 4));

    rig.server.kill_meter(firefox);
    assert_eq!(rig.next().await, Event::Levels(vec![(4, 0.0)]));
}

// ---- losing the server --------------------------------------------------

#[tokio::test]
async fn losing_the_server_in_the_middle_of_a_request_is_survived() {
    let mut rig = Rig::with_firefox().await;
    rig.metering(true).await;
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;

    // The server dies while it should answer a volume change, and stays
    // down until we bring it back.
    let parked = rig.server.socket.with_extension("off");
    std::fs::rename(&rig.server.socket, &parked).unwrap();
    rig.server.world().hang_up_on_volume = true;
    let set = rig
        .ask(|reply| Cmd::SetVolume {
            id: 4,
            volume: 0.5,
            reply,
        })
        .await;
    assert_eq!(set, Err(EngineError::Unavailable));

    // Clients are told that everything is gone.
    let mut gone = vec![rig.next().await, rig.next().await];
    gone.sort_by_key(|event| matches!(event, Event::StreamRemoved(_)));
    assert_eq!(gone, vec![Event::OutputsChanged, Event::StreamRemoved(4)]);

    // While it is down, questions get honest answers at once.
    assert_eq!(rig.ask(Cmd::Backend).await, "");
    assert_eq!(rig.streams().await, vec![]);
    assert_eq!(rig.outputs().await, vec![]);
    assert_eq!(
        rig.ask(|reply| Cmd::SetMute {
            id: 4,
            muted: true,
            reply
        })
        .await,
        Err(EngineError::Unavailable)
    );

    // It comes back: everything is announced again and the meters return
    // without the watching client doing anything.
    std::fs::rename(&parked, &rig.server.socket).unwrap();
    rig.until("Firefox is back", |e| {
        matches!(e, Event::StreamAdded(s) if s.id == 4).then_some(())
    })
    .await;
    assert_eq!(rig.server.world().connections, 2);
    rig.meters_are(&[(None, 100), (Some(3), 100)]).await;
    assert_eq!(rig.ask(Cmd::Backend).await, "pipewire");
}

#[tokio::test]
async fn a_server_restart_between_requests_is_survived() {
    let mut rig = Rig::with_firefox().await;
    rig.server.hang_up();
    rig.until("streams are reported gone", |e| {
        (*e == Event::StreamRemoved(4)).then_some(())
    })
    .await;
    rig.until("and come back", |e| {
        matches!(e, Event::StreamAdded(s) if s.id == 4).then_some(())
    })
    .await;
    assert_eq!(rig.server.world().connections, 2);
}
