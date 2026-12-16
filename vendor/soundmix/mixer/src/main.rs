// SPDX-License-Identifier: Apache-2.0
//! The SoundMix mixer window.
//!
//! All of the interface is QML (see `qml/`). This binary starts Qt and
//! provides `Engine`, the QML object that speaks to the SoundMix engine over
//! the session D-Bus (`data/dbus/io.github.djshiye.SoundMix.Mixer1.xml`).

mod dbus;
mod engine;
mod icons;
mod model;

use std::process::ExitCode;
use std::sync::atomic::{AtomicBool, Ordering};

use cxx_qt_lib::{QGuiApplication, QQmlApplicationEngine, QString, QUrl};

const APP_ID: &str = "io.github.djshiye.SoundMix";
const MAIN_QML: &str = "qrc:/qt/qml/io/github/djshiye/soundmix/qml/Main.qml";

/// Shown when the window cannot be built. Qt prints the exact reason just
/// above it; the usual one is a Qt package that is not installed.
const NO_WINDOW_HELP: &str = "\
soundmix-mixer: the mixer window could not be opened (Qt's own message is above).
It needs Qt 6.5 or newer with the QML modules QtQuick, QtQuick.Layouts and QtCore:
  Fedora:         sudo dnf install qt6-qtdeclarative
  Ubuntu, Debian: sudo apt install qml6-module-qtquick qml6-module-qtquick-window \\
                  qml6-module-qtquick-layouts qml6-module-qtcore qml6-module-qtqml-workerscript
  Arch:           sudo pacman -S qt6-declarative
The top-bar menu keeps working without this window.";

static WINDOW_FAILED: AtomicBool = AtomicBool::new(false);

fn main() -> ExitCode {
    cxx_qt::init_crate!(soundmix_mixer);
    cxx_qt::init_qml_module!("io.github.djshiye.soundmix");

    let mut app = QGuiApplication::new();
    let Some(mut app) = app.as_mut() else {
        eprintln!("soundmix-mixer: Qt could not start.");
        return ExitCode::FAILURE;
    };
    // Used for the settings file and to match the window to its launcher.
    app.as_mut()
        .set_organization_name(&QString::from("SoundMix"));
    app.as_mut()
        .set_organization_domain(&QString::from("djshiye.github.io"));
    app.as_mut()
        .set_application_name(&QString::from("SoundMix"));
    QGuiApplication::set_desktop_file_name(&QString::from(APP_ID));

    let mut qml = QQmlApplicationEngine::new();
    let Some(mut qml) = qml.as_mut() else {
        eprintln!("soundmix-mixer: Qt's QML engine could not start.");
        return ExitCode::FAILURE;
    };
    // Without this the program would keep running with no window at all, for
    // example when a QML module is not installed.
    qml.as_mut()
        .on_object_creation_failed(|_, _| WINDOW_FAILED.store(true, Ordering::Relaxed))
        .release();
    qml.as_mut().load(&QUrl::from(MAIN_QML));
    if WINDOW_FAILED.load(Ordering::Relaxed) {
        eprintln!("{NO_WINDOW_HELP}");
        return ExitCode::FAILURE;
    }

    let code = app.exec();
    ExitCode::from(u8::try_from(code).unwrap_or(1))
}
