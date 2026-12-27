//! Optional, same-host, one-to-one NCP exchange channel over iceoryx2.
//!
//! Use a fresh name and a private IPC environment for each pair. Wait for
//! `Server::bind` to succeed before calling `connect`. Never move an
//! outstanding request to a different connection. See the crate README.

#[cfg(feature = "benchmark")]
pub mod benchmark;
#[cfg(feature = "ipc")]
mod channel;
#[cfg(feature = "ipc")]
mod ports;
pub mod selection;

#[cfg(feature = "ipc")]
pub use channel::{connect, IceoryxChannel, Server, StopHandle};
