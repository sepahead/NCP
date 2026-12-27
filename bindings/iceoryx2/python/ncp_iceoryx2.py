"""Optional client for a Rust NCP iceoryx2 server in a trusted local IPC domain."""

import ctypes
import importlib.metadata
import re
import threading
import time
from typing import Any, Protocol, cast

import iceoryx2 as iox
from ncp import HANDSHAKE_BOUND, MAX_BOUND, FrameError
from ncp.frame import HEADER_BYTES, remaining_length


class _Builder(Protocol):
    # iceoryx2 attaches this method at import time in request_response_extensions.py.
    def request_response(self, request: type, response: type) -> iox.ServiceBuilderRequestResponse: ...


class _ClientBuilder(Protocol):
    def initial_max_slice_len(self, value: int) -> iox.PortFactoryClient: ...


def _positive(seconds: float) -> float:
    if type(seconds) not in (int, float) or not 0 < seconds <= threading.TIMEOUT_MAX:
        raise ValueError("expected a positive finite timeout in seconds")
    return float(seconds)


def _open(name: str, capacity: int) -> Any:
    if importlib.metadata.version("iceoryx2") != "0.11.0":
        raise ConnectionError("expected iceoryx2 0.11.0 at both endpoints")
    config = iox.config.default()
    config.global_cfg.prefix = iox.FileName.new("ncp2_")
    node = (
        iox.NodeBuilder.new()
        .config(config)
        .signal_handling_mode(iox.SignalHandlingMode.Disabled)
        .create(iox.ServiceType.Ipc)
    )
    service_name = iox.ServiceName.new(f"ncp2/iox011/frame/{capacity}/{name}")
    builder = cast(_Builder, node.service_builder(service_name))
    service = (
        builder.request_response(iox.Slice[ctypes.c_uint8], iox.Slice[ctypes.c_uint8])
        .enable_safe_overflow_for_requests(False)
        .enable_safe_overflow_for_responses(False)
        .enable_fire_and_forget_requests(False)
        .open()
    )
    spec = service.static_config
    if (
        spec.max_nodes != 2
        or spec.max_clients != 1
        or spec.max_servers != 1
        or spec.max_active_requests_per_client != 1
        or spec.max_loaned_requests != 1
        or spec.max_response_buffer_size != 1
        or spec.max_borrowed_responses_per_pending_response != 1
        or service.dynamic_config.number_of_servers != 1
    ):
        raise ConnectionError("expected a dedicated server")
    return (
        cast(_ClientBuilder, service.client_builder())
        .initial_max_slice_len(capacity)
        .max_active_requests(1)
        .backpressure_strategy(iox.BackpressureStrategy.DiscardData)
        .create()
    )


class IceoryxChannel:
    """One request at a time. Pass the channel to one ncp.Client. No retries."""

    __slots__ = ("_capacity", "_deadline", "_lock", "_pending", "_port", "_receiving", "_timeout")
    local = False  # Only pipes and Unix sockets can omit a digest check.
    lossy = False

    def __init__(self, name: str, capacity: int, timeout: float) -> None:
        if not isinstance(name, str) or not re.fullmatch("[a-z0-9-]{1,48}", name):
            raise ValueError("invalid IPC service name")
        if type(capacity) is not int or not HANDSHAKE_BOUND <= capacity <= MAX_BOUND:
            raise ValueError("invalid IPC capacity")
        self._timeout = _positive(timeout)
        self._capacity = capacity
        self._lock = threading.Lock()
        self._pending: Any = None
        self._receiving = False
        self._deadline = 0.0
        try:
            self._port = _open(name, capacity)
        except Exception as exc:
            raise ConnectionError("cannot open the designated iceoryx2 service") from exc

    def _retire(self) -> None:
        if self._pending is not None:
            self._pending.delete()
            self._pending = None
        if self._port is not None:
            self._port.delete()
            self._port = None

    def close(self) -> None:
        """Release the pending request and port. No network operation or replay."""
        with self._lock:
            self._retire()

    def send(self, frame: bytes) -> None:
        """Copy one complete frame into one loan. The budget starts here."""
        with self._lock:
            if self._port is None:
                raise EOFError("closed")
            if self._pending is not None:
                raise BlockingIOError("a request is already outstanding")
            if type(frame) is not bytes or not 0 < len(frame) <= self._capacity:
                raise OSError("invalid frame size or type")
            self._deadline = time.monotonic() + self._timeout
            try:
                loan = self._port.loan_slice_uninit(len(frame))
                with loan.payload().as_memory_view().cast("B") as view:
                    view[:] = frame
                if time.monotonic() >= self._deadline:
                    raise TimeoutError("send timeout")
                self._pending = loan.assume_init().send()
                if self._pending.number_of_server_connections != 1:
                    raise ConnectionError("no dedicated server")
            except Exception as exc:
                self._retire()
                raise OSError("iceoryx2 send failed") from exc

    def receive(self, bound: int, timeout: float | None = None) -> bytes:
        """Check the header before copying. The SDK verifies digest or HMAC."""
        with self._lock:
            if self._pending is None or self._receiving:
                raise EOFError("no outstanding request available")
            self._receiving = True
        try:
            deadline = self._deadline
            if timeout is not None:
                deadline = min(deadline, time.monotonic() + _positive(timeout))
            while True:
                with self._lock:
                    if self._pending is None:
                        raise EOFError("closed")
                    if time.monotonic() >= deadline:
                        raise TimeoutError("iceoryx2 reply timeout")
                    response = self._pending.receive()
                    if response is not None:
                        try:
                            with response.payload().as_memory_view().cast("B") as view:
                                size = HEADER_BYTES + remaining_length(view, min(self._capacity, bound))
                                if size != len(view):
                                    raise FrameError("sample length differs from frame length")
                                frame = bytes(view)
                        finally:
                            response.delete()
                        if time.monotonic() >= deadline:
                            raise TimeoutError("iceoryx2 reply timeout")
                        self._pending.delete()
                        self._pending = None
                        return frame
                    if not self._pending.is_connected and not self._pending.has_response:
                        raise EOFError("server disconnected")
                time.sleep(0.0001)
        except (FrameError, OSError, EOFError):
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise OSError("iceoryx2 receive failed") from exc
        finally:
            with self._lock:
                self._receiving = False
