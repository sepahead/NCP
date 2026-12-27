//! One fixed-capacity iceoryx2 request/response pair. No NCP decoding here.

use iceoryx2::{pending_response::PendingResponse, port, prelude::*, service::port_factory};
use std::io::{self, Error, ErrorKind};
use std::sync::Arc;
use std::time::{Duration, Instant};

type Ipc = ipc_threadsafe::Service;
type Factory = port_factory::request_response::PortFactory<Ipc, [u8], (), [u8], ()>;
type ClientPort = port::client::Client<Ipc, [u8], (), [u8], ()>;
type ServerPort = port::server::Server<Ipc, [u8], (), [u8], ()>;
type Pending = PendingResponse<Ipc, [u8], (), [u8], ()>;

fn service(
    name: &str,
    capacity: usize,
    timeout: Duration,
    kind: &str,
    create: bool,
) -> io::Result<Factory> {
    if !(1..=48).contains(&name.len())
        || !name
            .bytes()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
        || !(ncp::HANDSHAKE_BOUND..=ncp::MAX_BOUND).contains(&capacity)
        || timeout.is_zero()
        || Instant::now().checked_add(timeout).is_none()
    {
        return Err(Error::new(
            ErrorKind::InvalidInput,
            "invalid service name, capacity or timeout",
        ));
    }
    let mut config = Config::default();
    // Separate the node/resource namespace from unrelated iceoryx2 applications.
    config.global.prefix = FileName::new(b"ncp2_").map_err(Error::other)?;
    let node = NodeBuilder::new()
        .config(&config)
        .signal_handling_mode(SignalHandlingMode::Disabled)
        .create::<Ipc>()
        .map_err(Error::other)?;
    let name =
        ServiceName::new(&format!("ncp2/iox011/{kind}/{capacity}/{name}")).map_err(Error::other)?;
    let builder = node
        .service_builder(&name)
        .request_response::<[u8], [u8]>()
        .max_nodes(2)
        .max_clients(1)
        .max_servers(1)
        .max_loaned_requests(1)
        .max_active_requests_per_client(1)
        .max_borrowed_responses_per_pending_response(1)
        .max_response_buffer_size(1)
        .enable_safe_overflow_for_requests(false)
        .enable_safe_overflow_for_responses(false)
        .enable_fire_and_forget_requests(false);
    if create {
        return builder.create().map_err(Error::other);
    }
    let service = builder.open().map_err(Error::other)?;
    // Opening checks minimum counts. Require exact limits, not a multicast service.
    let spec = service.static_config();
    if spec.max_servers() != 1
        || spec.max_clients() != 1
        || spec.max_nodes() != 2
        || spec.max_loaned_requests() != 1
        || spec.max_active_requests_per_client() != 1
        || spec.max_borrowed_responses_per_pending_response() != 1
        || spec.max_response_buffer_size() != 1
        || service.dynamic_config().number_of_servers() != 1
    {
        return Err(Error::new(
            ErrorKind::NotConnected,
            "expected one ready dedicated server",
        ));
    }
    Ok(service)
}

fn elapsed(start: Instant, limit: Duration) -> io::Result<Duration> {
    let age = start.elapsed();
    if age >= limit {
        return Err(ErrorKind::TimedOut.into());
    }
    Ok(age)
}

fn pause(start: Instant, limit: Duration) -> io::Result<()> {
    let age = elapsed(start, limit)?;
    if age < Duration::from_micros(64) {
        std::hint::spin_loop();
    } else {
        std::thread::sleep((limit - age).min(Duration::from_micros(100)));
    }
    Ok(())
}

pub(crate) struct Sender {
    pending: Option<(Instant, Pending)>,
    client: Option<ClientPort>,
    timeout: Duration,
    capacity: usize,
}

impl Sender {
    pub(crate) fn connect(
        name: &str,
        capacity: usize,
        timeout: Duration,
        kind: &str,
    ) -> io::Result<Self> {
        let service = service(name, capacity, timeout, kind, false)?;
        let client = service
            .client_builder()
            .initial_max_slice_len(capacity)
            .max_active_requests(1)
            .backpressure_strategy(BackpressureStrategy::DiscardData)
            .create()
            .map_err(Error::other)?;
        Ok(Self {
            client: Some(client),
            pending: None,
            timeout,
            capacity,
        })
    }

    pub(crate) fn close(&mut self) {
        self.pending = None;
        self.client = None;
    }

    pub(crate) fn send(&mut self, bytes: &[u8]) -> io::Result<()> {
        if self.pending.is_some() {
            return Err(Error::new(
                ErrorKind::WouldBlock,
                "a request is already outstanding",
            ));
        }
        if bytes.is_empty() || bytes.len() > self.capacity {
            return Err(Error::new(ErrorKind::InvalidInput, "invalid request size"));
        }
        // Take the port: no error after send can leave a usable route.
        let client = self.client.take().ok_or(ErrorKind::BrokenPipe)?;
        let start = Instant::now();
        let request = client
            .loan_slice_uninit(bytes.len())
            .map_err(Error::other)?
            .write_from_slice(bytes);
        elapsed(start, self.timeout)?;
        let pending = request.send().map_err(Error::other)?;
        if pending.number_of_server_connections() != 1 {
            return Err(ErrorKind::NotConnected.into());
        }
        self.pending = Some((start, pending));
        self.client = Some(client);
        Ok(())
    }

    pub(crate) fn receive<T>(
        &mut self,
        copy: impl FnOnce(&[u8]) -> io::Result<T>,
    ) -> io::Result<T> {
        let (start, pending) = self.pending.take().ok_or(ErrorKind::NotConnected)?;
        let client = self.client.take().ok_or(ErrorKind::BrokenPipe)?;
        loop {
            elapsed(start, self.timeout)?;
            if let Some(response) = pending.receive().map_err(Error::other)? {
                let bytes = response.payload();
                if bytes.len() > self.capacity {
                    return Err(ErrorKind::InvalidData.into());
                }
                let result = copy(bytes)?;
                elapsed(start, self.timeout)?;
                self.client = Some(client);
                return Ok(result);
            }
            // Recheck the queue after observing disconnect: the server can drop
            // its request between our empty read and this check.
            if !pending.is_connected() && !pending.has_response() {
                return Err(ErrorKind::BrokenPipe.into());
            }
            pause(start, self.timeout)?;
        }
    }
}

pub(crate) struct Receiver {
    port: ServerPort,
    service: Factory,
    pub(crate) capacity: usize,
    timeout: Duration,
}

impl Receiver {
    pub(crate) fn bind(
        name: &str,
        capacity: usize,
        timeout: Duration,
        kind: &str,
    ) -> io::Result<Self> {
        let service = service(name, capacity, timeout, kind, true)?;
        let port = service
            .server_builder()
            .initial_max_slice_len(capacity)
            .max_loaned_responses_per_request(1)
            .backpressure_strategy(BackpressureStrategy::DiscardData)
            .create()
            .map_err(Error::other)?;
        Ok(Self {
            port,
            service,
            capacity,
            timeout,
        })
    }

    pub(crate) fn run(
        self,
        stopping: impl Fn() -> bool,
        mut reply: impl FnMut(&[u8]) -> io::Result<(Arc<Vec<u8>>, bool)>,
    ) -> io::Result<()> {
        let mut origin = None;
        let mut idle = Instant::now();
        loop {
            elapsed(idle, self.timeout)?;
            let Some(request) = self.port.receive().map_err(Error::other)? else {
                if stopping() {
                    return Ok(());
                }
                if origin.is_some() && self.service.dynamic_config().number_of_clients() == 0 {
                    return Err(ErrorKind::BrokenPipe.into());
                }
                pause(idle, self.timeout)?;
                continue;
            };
            if !request.is_connected()
                || *origin.get_or_insert(request.origin()) != request.origin()
            {
                return Err(ErrorKind::BrokenPipe.into());
            }
            elapsed(idle, self.timeout)?;
            if request.payload().len() > self.capacity {
                return Err(ErrorKind::InvalidData.into());
            }
            let (bytes, last) = reply(request.payload())?;
            if bytes.is_empty() || bytes.len() > self.capacity {
                return Err(ErrorKind::InvalidData.into());
            }
            request
                .loan_slice_uninit(bytes.len())
                .map_err(Error::other)?
                .write_from_slice(&bytes)
                .send()
                .map_err(Error::other)?;
            idle = Instant::now();
            // A concurrent stop must not destroy a published reply while the
            // client is copying it. Pending release is not an NCP acknowledgment.
            while request.is_connected() {
                pause(idle, self.timeout)?;
            }
            if last || stopping() {
                return Ok(());
            }
        }
    }
}
