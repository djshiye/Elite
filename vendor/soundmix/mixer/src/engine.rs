// SPDX-License-Identifier: Apache-2.0
//! `Engine`: what the QML window sees of the SoundMix engine.
//!
//! Qt's thread never waits on D-Bus. Requests from QML are handed to a worker
//! thread; everything the engine says comes back through `qt_thread().queue`.
//!
//! The bridge to C++ is the one place this program cannot avoid `unsafe`: it
//! has to declare Qt's own string type to the Rust side. Everywhere else in
//! the crate, unsafe code is refused (see `[lints]` in Cargo.toml). The code
//! the bridge generates also hands its object over in a `Box`, which one lint
//! would rather not see; that is the bridge's choice, not this file's.
#![allow(unsafe_code, clippy::unnecessary_box_returns)]

use std::pin::Pin;
use std::sync::mpsc::{self, Sender};

use cxx_qt::{CxxQtType, Threading};
use cxx_qt_lib::QString;

use crate::dbus::{self, Command, Update};
use crate::model::valid_volume;

/// Longest app key the window will pass on; the engine's own are far shorter.
const MAX_KEY: usize = 512;

#[cxx_qt::bridge]
pub mod qobject {
    unsafe extern "C++" {
        include!("cxx-qt-lib/qstring.h");
        type QString = cxx_qt_lib::QString;
    }

    extern "RustQt" {
        #[qobject]
        #[qml_element]
        #[qproperty(QString, state)]
        #[qproperty(QString, apps_json, cxx_name = "appsJson")]
        #[qproperty(QString, output_json, cxx_name = "outputJson")]
        type Engine = super::EngineRust;

        /// Levels to redraw, as JSON: `{"output": 0.4, "apps": {"key": 0.7}}`.
        /// `output` is left out when it did not change.
        #[qsignal]
        fn levels(self: Pin<&mut Engine>, json: QString);

        #[qinvokable]
        #[cxx_name = "setAppVolume"]
        fn set_app_volume(self: &Engine, key: &QString, volume: f64);

        #[qinvokable]
        #[cxx_name = "setAppMute"]
        fn set_app_mute(self: &Engine, key: &QString, muted: bool);

        #[qinvokable]
        #[cxx_name = "setOutputVolume"]
        fn set_output_volume(self: &Engine, volume: f64);

        #[qinvokable]
        #[cxx_name = "setOutputMute"]
        fn set_output_mute(self: &Engine, muted: bool);

        #[qinvokable]
        #[cxx_name = "watchLevels"]
        fn watch_levels(self: &Engine, enable: bool);

        #[qinvokable]
        fn retry(self: &Engine);
    }

    impl cxx_qt::Threading for Engine {}
    impl cxx_qt::Initialize for Engine {}
}

pub struct EngineRust {
    state: QString,
    apps_json: QString,
    output_json: QString,
    commands: Option<Sender<Command>>,
}

impl Default for EngineRust {
    fn default() -> Self {
        Self {
            state: QString::from("connecting"),
            apps_json: QString::from("[]"),
            output_json: QString::default(),
            commands: None,
        }
    }
}

impl cxx_qt::Initialize for qobject::Engine {
    fn initialize(mut self: Pin<&mut Self>) {
        let (commands, inbox) = mpsc::channel();
        self.as_mut().rust_mut().commands = Some(commands);

        let qt_thread = self.qt_thread();
        dbus::spawn(inbox, move |update| {
            // An error only means the window is already gone.
            let _ = qt_thread.queue(move |mut engine| match update {
                Update::State(state) => engine.as_mut().set_state(QString::from(state)),
                Update::Apps(json) => engine.as_mut().set_apps_json(QString::from(&json)),
                Update::Output(json) => engine.as_mut().set_output_json(QString::from(&json)),
                Update::Levels(json) => engine.as_mut().levels(QString::from(&json)),
            });
        });
    }
}

impl qobject::Engine {
    fn send(&self, command: Command) {
        if let Some(commands) = &self.rust().commands {
            // The worker lives as long as the process.
            let _ = commands.send(command);
        }
    }

    fn app_key(key: &QString) -> Option<String> {
        let key = key.to_string();
        (!key.is_empty() && key.len() <= MAX_KEY).then_some(key)
    }

    fn set_app_volume(&self, key: &QString, volume: f64) {
        if let (Some(key), Some(volume)) = (Self::app_key(key), valid_volume(volume)) {
            self.send(Command::SetAppVolume(key, volume));
        }
    }

    fn set_app_mute(&self, key: &QString, muted: bool) {
        if let Some(key) = Self::app_key(key) {
            self.send(Command::SetAppMute(key, muted));
        }
    }

    fn set_output_volume(&self, volume: f64) {
        if let Some(volume) = valid_volume(volume) {
            self.send(Command::SetOutputVolume(volume));
        }
    }

    fn set_output_mute(&self, muted: bool) {
        self.send(Command::SetOutputMute(muted));
    }

    fn watch_levels(&self, enable: bool) {
        self.send(Command::WatchLevels(enable));
    }

    fn retry(&self) {
        self.send(Command::Retry);
    }
}
