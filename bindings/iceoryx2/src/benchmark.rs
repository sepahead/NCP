//! Matched transport control **without** NCP. Only for local experiments.
//! These ports cannot open the NCP service. The harness must check payloads.

use crate::ports;
use std::{io, sync::Arc, time::Duration};

/// One raw request/reply client, not an NCP channel.
pub struct RawClient(ports::Sender);

impl std::fmt::Debug for RawClient {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("RawClient").finish_non_exhaustive()
    }
}

/// One raw responder.
pub struct RawServer(ports::Receiver);

impl std::fmt::Debug for RawServer {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("RawServer").finish_non_exhaustive()
    }
}

/// Connect to the control service, with the same capacity and polling rules as NCP.
pub fn connect(name: &str, capacity: usize, timeout: Duration) -> io::Result<RawClient> {
    ports::Sender::connect(name, capacity, timeout, "control").map(RawClient)
}

/// Create the control service.
pub fn bind(name: &str, capacity: usize, idle_timeout: Duration) -> io::Result<RawServer> {
    ports::Receiver::bind(name, capacity, idle_timeout, "control").map(RawServer)
}

impl RawClient {
    /// Exchange bytes once. No NCP framing, digest or retries.
    pub fn call(&mut self, bytes: &[u8]) -> io::Result<Vec<u8>> {
        self.0.send(bytes)?;
        self.0.receive(|reply| Ok(reply.to_vec()))
    }
}

impl RawServer {
    /// Send the returned bytes. If the boolean is true, end the trial.
    pub fn serve(
        self,
        mut reply: impl FnMut(&[u8]) -> io::Result<(Vec<u8>, bool)>,
    ) -> io::Result<()> {
        self.0.run(
            || false,
            |bytes| {
                // Match the NCP owner's owned request snapshot, not a borrowed
                // shared-memory read, even though this control does not decode it.
                let snapshot = bytes.to_vec();
                let (response, last) = reply(&snapshot)?;
                Ok((Arc::new(response), last))
            },
        )
    }
}
