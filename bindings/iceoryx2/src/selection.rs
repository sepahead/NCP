//! Deterministic preflight for one known peer. Never discovers a peer or
//! changes a running session. A trusted launcher supplies the ordered offers,
//! the readiness checks, credentials and the actual connection factory.

use ncp::{Channel, ChannelError, Client, Contract, Key, HANDSHAKE_BOUND, MAX_BOUND};
use std::io;

/// Transport explicitly offered by both endpoints.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Transport {
    /// Dedicated local shared-memory pair.
    Iceoryx2,
    /// Direct child.
    Pipe,
    /// Private Unix domain socket.
    Unix,
    /// Both endpoints constrained to loopback.
    LoopbackTcp,
    /// TCP with TLS 1.3 and peer certificates.
    TlsTcp,
    /// Configured Zenoh queryable, no discovery by this selector.
    Zenoh,
}

/// Deployment checks. NCP frame authentication is independent of these checks.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Protection {
    /// The process environment admits only the intended local endpoints.
    PrivateLocal,
    /// Both peers check certificates and the client checks the server name.
    MutualTls,
    /// Mutual TLS plus service-specific access control on both peers.
    MutualTlsAcl,
}

/// One route to the same logical owner and contract. Never put a secret in a label.
#[derive(Debug, Clone, Copy)]
pub struct Route<'a> {
    /// Kind of channel to construct.
    pub transport: Transport,
    /// The intended peer has agreed to this route.
    pub offered: bool,
    /// Local implementation, resources, permissions and peer endpoint are ready.
    /// For Zenoh, this includes a check that compression is off at both endpoints.
    pub available: bool,
    /// Maximum supported frame bytes, including the envelope and digest.
    pub capacity: usize,
    /// Trust policy already enforced by the deployment, not a requested setting.
    pub protection: Protection,
    /// Shared-key identifier, or `None` for SHA-256. Not a key.
    pub credential: Option<&'a str>,
}

/// Requirements common to every candidate. Unknown locality is not same-host.
#[derive(Debug, Clone, Copy)]
pub struct Requirements<'a> {
    /// The caller positively established that both processes share one host.
    pub same_host: bool,
    /// NCP bound to request. The owner still negotiates the actual bound.
    pub bound: usize,
    /// Required frame key label, or `None` for SHA-256.
    pub credential: Option<&'a str>,
}

impl Requirements<'_> {
    /// Index of the first eligible offer. Never probe a network or send a frame.
    pub fn select(&self, routes: &[Route<'_>]) -> Option<usize> {
        use Protection::{MutualTls, MutualTlsAcl, PrivateLocal};
        use Transport::{Iceoryx2, LoopbackTcp, Pipe, TlsTcp, Unix, Zenoh};
        if !(HANDSHAKE_BOUND..=MAX_BOUND).contains(&self.bound)
            || self.credential.is_some_and(str::is_empty)
        {
            return None;
        }
        routes.iter().position(|route| {
            route.offered
                && route.available
                && (self.bound..=MAX_BOUND).contains(&route.capacity)
                && route.credential == self.credential
                && match route.transport {
                    Iceoryx2 | Pipe | Unix | LoopbackTcp => {
                        self.same_host && route.protection == PrivateLocal
                    }
                    TlsTcp => route.protection == MutualTls,
                    Zenoh => route.protection == MutualTlsAcl,
                }
        })
    }

    /// Construct one unopened client. The caller must map the selected index to
    /// its exact preconfigured endpoint and use the key for the agreed label.
    /// The connector is consumed once. Even a setup error cannot trigger a
    /// second attempt. Pass `Box<dyn Channel>` for heterogeneous routes.
    pub fn prepare<C: Channel>(
        &self,
        routes: &[Route<'_>],
        contract: &Contract,
        key: Option<Key>,
        connect: impl FnOnce(usize) -> io::Result<C>,
    ) -> io::Result<Client<Selected<C>>> {
        if key.is_some() != self.credential.is_some() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "frame credentials do not match the policy",
            ));
        }
        let index = self
            .select(routes)
            .ok_or_else(|| io::Error::new(io::ErrorKind::NotConnected, "no eligible route"))?;
        let mut channel = connect(index)?;
        if channel.lossy() != (routes[index].transport == Transport::Zenoh) {
            channel.close();
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "unexpected retry semantics",
            ));
        }
        let selected = Selected { index, channel };
        let client = Client::new(selected, contract)
            .with_bound(self.bound)
            .with_retries(0);
        Ok(match key {
            Some(key) => client.with_key(key),
            None => client,
        })
    }
}

/// A fixed channel. No list, factory, spare channel or digest opt-out remains.
#[derive(Debug)]
pub struct Selected<C> {
    index: usize,
    channel: C,
}

impl<C> Selected<C> {
    /// The position in the launcher's original ordered list.
    pub fn index(&self) -> usize {
        self.index
    }
}

impl<C: Channel> Channel for Selected<C> {
    fn lossy(&self) -> bool {
        self.channel.lossy()
    }
    fn send(&mut self, frame: &[u8]) -> io::Result<()> {
        self.channel.send(frame)
    }
    fn receive(&mut self, bound: usize) -> Result<Vec<u8>, ChannelError> {
        self.channel.receive(bound)
    }
    fn close(&mut self) {
        self.channel.close();
    }
}
