//! The audio backend: the PulseAudio native protocol, which both PipeWire
//! (through `pipewire-pulse`) and PulseAudio serve.

pub mod conn;

pub use conn::{Conn, ConnError, Incoming};
