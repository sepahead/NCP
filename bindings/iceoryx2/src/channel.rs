use crate::ports;
use ncp::frame::{remaining_length, HEADER_BYTES};
use ncp::{Channel, ChannelError, FrameError, Handler, Owner};
use std::io::{self, Error, ErrorKind};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;

fn check_header(bytes: &[u8], bound: usize) -> Result<(), FrameError> {
    if remaining_length(bytes, bound)? + HEADER_BYTES != bytes.len() {
        return Err(FrameError("sample length differs from frame length".into()));
    }
    Ok(())
}

/// Client port. The client permits no copies and cannot disable digest checks.
/// A failure after sending retires this port, not just the pending request.
pub struct IceoryxChannel(ports::Sender);

impl std::fmt::Debug for IceoryxChannel {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("IceoryxChannel").finish_non_exhaustive()
    }
}

/// Connect to one ready server in the same trusted IPC domain. `capacity`
/// must match the server. `timeout` starts at send and includes the time
/// between the client's `start` and `finish` calls. It is not a deadline
/// on service creation, NCP decoding or application execution.
pub fn connect(name: &str, capacity: usize, timeout: Duration) -> io::Result<IceoryxChannel> {
    ports::Sender::connect(name, capacity, timeout, "frame").map(IceoryxChannel)
}

impl Channel for IceoryxChannel {
    fn lossy(&self) -> bool {
        false
    }

    fn send(&mut self, frame: &[u8]) -> io::Result<()> {
        self.0.send(frame)
    }

    fn receive(&mut self, bound: usize) -> Result<Vec<u8>, ChannelError> {
        self.0
            .receive(|bytes| {
                check_header(bytes, bound).map_err(|e| Error::new(ErrorKind::InvalidData, e))?;
                Ok(bytes.to_vec())
            })
            .map_err(|error| match error.kind() {
                ErrorKind::TimedOut => ChannelError::Timeout,
                ErrorKind::InvalidData => ChannelError::BadFrame(FrameError(error.to_string())),
                _ => ChannelError::Closed(error),
            })
    }

    fn close(&mut self) {
        self.0.close();
    }
}

#[derive(Debug, Default)]
struct State {
    stopping: AtomicBool,
    active: AtomicBool,
}

/// Control one server from another thread without sharing the owner.
#[derive(Debug, Clone)]
pub struct StopHandle(Arc<State>);

impl StopHandle {
    /// Ask the server to retire. Does not cancel an admitted operation.
    /// Join the serving thread to wait for application cleanup and port release.
    pub fn stop(&self) {
        self.0.stopping.store(true, Ordering::Release);
    }

    /// A snapshot: one after accepting open and zero before open or after retirement.
    pub fn sessions(&self) -> usize {
        usize::from(self.0.active.load(Ordering::Acquire))
    }

    fn stopping(&self) -> bool {
        self.0.stopping.load(Ordering::Acquire)
    }
}

/// One server port for one client. Allocate a separate port for each session.
pub struct Server {
    port: ports::Receiver,
    control: StopHandle,
}

impl std::fmt::Debug for Server {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Server")
            .field("capacity", &self.port.capacity)
            .finish_non_exhaustive()
    }
}

impl Server {
    /// Create, never join, a dedicated service. Use 1–48 lowercase ASCII letters,
    /// digits or hyphens. `capacity` in bytes must be a valid NCP session bound.
    /// `idle_timeout` limits the wait for a request or the release of a
    /// reply. It never expires an operation during execution.
    pub fn bind(name: &str, capacity: usize, idle_timeout: Duration) -> io::Result<Self> {
        let port = ports::Receiver::bind(name, capacity, idle_timeout, "frame")?;
        Ok(Self {
            port,
            control: StopHandle(Arc::default()),
        })
    }

    /// Retain this handle before moving the server into its serving thread.
    pub fn stop_handle(&self) -> StopHandle {
        self.control.clone()
    }

    /// Serve a fresh, digest-checking owner until close, terminal response,
    /// bad frame, peer loss or idle expiry. The session bound cannot exceed
    /// this port's capacity. `owner.finish` runs before a terminal send.
    pub fn serve_one<H: Handler>(self, mut owner: Owner<H>) -> io::Result<&'static str> {
        if owner.session().is_some() || !owner.check_digests() {
            owner.finish("lost");
            return Err(Error::new(
                ErrorKind::InvalidInput,
                "expected a fresh owner with digest checks",
            ));
        }
        let max = owner.config().max_bound.min(self.port.capacity);
        let mut owner = owner.with_max_bound(max);
        // An application panic releases the port and the owner's membership.
        // Never use the interrupted state for another request or synthesize a verdict.
        let control = self.stop_handle();
        let result =
            std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.run(&mut owner)));
        control.0.active.store(false, Ordering::Release);
        owner.finish(match &result {
            Ok(Ok(reason)) => reason,
            _ => "lost",
        });
        match result {
            Ok(outcome) => outcome,
            Err(payload) => std::panic::resume_unwind(payload),
        }
    }

    fn run<H: Handler>(self, owner: &mut Owner<H>) -> io::Result<&'static str> {
        let mut terminal = None;
        let control = self.control;
        self.port.run(
            || control.stopping(),
            |bytes| {
                let decoded =
                    check_header(bytes, owner.bound()).and_then(|()| owner.decode(bytes.to_vec()));
                let reply = match decoded {
                    Ok(request)
                        if ncp::messages::foreign(&request.message)
                            || ncp::messages::check_request(&request.message).is_ok() =>
                    {
                        // After possible dispatch, even an unexpected codec error
                        // must not produce a bad_frame verdict of non-execution.
                        // The last stop check before dispatch is the admission boundary.
                        // A concurrent request to stop waits for this operation's reply.
                        if control.stopping() {
                            owner.stop();
                        }
                        let reply = owner.handle_decoded(&request).map_err(Error::other)?;
                        if owner.closed() {
                            terminal = Some("closed");
                        } else if owner.ended() {
                            terminal = Some("ended");
                        } else if owner.state().stopping || control.stopping() {
                            terminal = Some("shutdown");
                        }
                        reply
                    }
                    _ => {
                        terminal = Some("bad_frame");
                        let chain = owner
                            .session()
                            .zip(owner.state().kept.as_ref().map(|k| k.identity.as_str()));
                        Arc::new(ncp::messages::bad_frame_response(owner.key(), chain))
                    }
                };
                control.0.active.store(
                    terminal.is_none() && owner.session().is_some(),
                    Ordering::Release,
                );
                if let Some(reason) = terminal {
                    owner.finish(reason);
                }
                Ok((reply, terminal.is_some()))
            },
        )?;
        Ok(terminal.unwrap_or("shutdown"))
    }
}
