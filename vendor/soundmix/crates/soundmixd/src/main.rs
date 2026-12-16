//! `soundmixd`: the SoundMix audio engine.
//!
//! A small per-user daemon that lists the applications playing sound, changes
//! their volume and mute state, and meters them live, over the session D-Bus.
//! It runs unprivileged, opens no network sockets and executes nothing.

mod dbus;
mod desktop;
mod engine;
mod model;
mod pulse;
mod sandbox;

use std::{io::IsTerminal, process::ExitCode};

use tokio::{
    signal::unix::{SignalKind, signal},
    sync::mpsc,
};

const HELP: &str = "\
soundmixd: the SoundMix audio engine

Usage: soundmixd [--version | --help]

Serves io.github.djshiye.SoundMix on the session bus. It is normally started
on demand by D-Bus; there is nothing to configure.

Environment:
  SOUNDMIX_LOG   log filter, e.g. `debug` (default: `info`)";

fn main() -> ExitCode {
    match std::env::args().nth(1).as_deref() {
        None => {}
        Some("--version" | "-V") => {
            println!("soundmixd {}", env!("CARGO_PKG_VERSION"));
            return ExitCode::SUCCESS;
        }
        Some("--help" | "-h") => {
            println!("{HELP}");
            return ExitCode::SUCCESS;
        }
        Some(other) => {
            eprintln!("soundmixd: unknown argument `{other}`\n\n{HELP}");
            return ExitCode::from(2);
        }
    }

    let filter = tracing_subscriber::EnvFilter::try_from_env("SOUNDMIX_LOG")
        .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info"));
    tracing_subscriber::fmt()
        .with_env_filter(filter)
        .with_writer(std::io::stderr)
        // Colour only for a person at a terminal, never in the journal.
        .with_ansi(std::io::stderr().is_terminal())
        .without_time() // the journal adds its own timestamps
        .init();

    // Confine the filesystem now, while the main thread is the only thread.
    // Landlock restricts the calling thread and the threads it creates
    // afterwards, never threads that already exist. The runtime below and
    // its blocking pool (desktop scan, cookie reads) are created from this
    // thread later, so they all inherit the restriction. Building the runtime
    // first would leave any thread it had started unconfined.
    let sandbox = sandbox::enter();
    tracing::info!("filesystem sandbox: {sandbox}");

    // One thread is plenty: the daemon only reacts to events.
    let runtime = match tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
    {
        Ok(runtime) => runtime,
        Err(error) => {
            tracing::error!(%error, "could not start the async runtime");
            return ExitCode::FAILURE;
        }
    };
    match runtime.block_on(run()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            tracing::error!(%error, "soundmixd stopped");
            ExitCode::FAILURE
        }
    }
}

async fn run() -> Result<(), Box<dyn std::error::Error>> {
    let (cmd_tx, cmd_rx) = mpsc::channel(64);
    let (event_tx, event_rx) = mpsc::channel(256);

    let (connection, watchers) = dbus::serve(cmd_tx.clone()).await?;
    tracing::info!(
        name = dbus::BUS_NAME,
        version = env!("CARGO_PKG_VERSION"),
        "serving on the session bus"
    );

    let engine = tokio::spawn(engine::Engine::new(cmd_rx, event_tx).run());
    let pump = tokio::spawn(dbus::pump_events(connection.clone(), event_rx));
    let mut reaper = tokio::spawn(dbus::reap_watchers(connection.clone(), watchers, cmd_tx));

    let mut terminate = signal(SignalKind::terminate())?;
    let mut interrupt = signal(SignalKind::interrupt())?;
    tokio::select! {
        _ = terminate.recv() => tracing::info!("terminated"),
        _ = interrupt.recv() => tracing::info!("interrupted"),
        ended = engine => tracing::warn!(?ended, "the engine stopped"),
        ended = pump => tracing::warn!(?ended, "the session bus went away"),
        // The reaper listens to the bus all the time, so it is the one that
        // notices a bus that closed while nothing was being sent. Without
        // this the engine would outlive its session.
        ended = &mut reaper => tracing::warn!(?ended, "the session bus went away"),
    }
    reaper.abort();
    // The bus may already be gone, and then there is nothing left to close.
    if let Err(error) = connection.close().await {
        tracing::debug!(%error, "closing the bus connection");
    }
    Ok(())
}
