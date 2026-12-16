// SPDX-License-Identifier: Apache-2.0
use cxx_qt_build::{CxxQtBuilder, QmlModule};

fn main() {
    // The module carries the Rust `Engine` type. The QML files go in as plain
    // resources under the module's path, not as files of the module, on
    // purpose: for a module's own files the build runs Qt's ahead-of-time QML
    // compiler, and the C++ it generates links Qt's private API. A package
    // built that way only installs next to the exact Qt version it was built
    // with. As plain resources the same files are compiled by Qt when the
    // window starts, which a window this small does not notice.
    CxxQtBuilder::new_qml_module(QmlModule::new("io.github.djshiye.soundmix"))
        .qt_module("Quick")
        .files(["src/engine.rs"])
        .qrc_resources([
            "qml/Main.qml",
            "qml/MixerWindow.qml",
            "qml/ChannelStrip.qml",
            "qml/Fader.qml",
            "qml/AppIcon.qml",
            "qml/Glyph.qml",
            "qml/Toggle.qml",
            "qml/Theme.qml",
        ])
        .build();
}
