"""Pre-open selection for a known peer. No discovery or iceoryx2 import."""

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum, auto

import ncp
from ncp.frame import check_key


class Transport(Enum):
    ICEORYX2 = auto()
    PIPE = auto()
    UNIX = auto()
    LOOPBACK_TCP = auto()
    TLS_TCP = auto()
    ZENOH = auto()


class Protection(Enum):
    PRIVATE_LOCAL = auto()
    MUTUAL_TLS = auto()
    MUTUAL_TLS_ACL = auto()


@dataclass(frozen=True, slots=True)
class Route:
    """Facts established by the launcher for one endpoint. Credential is a label, not a key."""

    transport: Transport
    offered: bool
    available: bool
    capacity: int
    protection: Protection
    credential: str | None


@dataclass(frozen=True, slots=True)
class Requirements:
    """One trusted manifest and contract per invocation. Match the Rust selection rules."""

    same_host: bool
    bound: int
    credential: str | None

    def select(self, routes: Sequence[Route]) -> int | None:
        """Return the first eligible index, or None without calling a connector."""
        if type(self.bound) is not int or not ncp.HANDSHAKE_BOUND <= self.bound <= ncp.MAX_BOUND:
            return None
        if self.credential is not None and (type(self.credential) is not str or not self.credential):
            return None
        for index, route in enumerate(routes):
            if (
                route.offered is not True
                or route.available is not True
                or type(route.capacity) is not int
                or not self.bound <= route.capacity <= ncp.MAX_BOUND
                or type(route.credential) is not type(self.credential)
                or route.credential != self.credential
            ):
                continue
            if route.transport is Transport.ZENOH:
                if route.protection is Protection.MUTUAL_TLS_ACL:
                    return index
            elif route.transport is Transport.TLS_TCP:
                if route.protection is Protection.MUTUAL_TLS:
                    return index
            elif (
                route.transport in (Transport.ICEORYX2, Transport.PIPE, Transport.UNIX, Transport.LOOPBACK_TCP)
                and self.same_host is True
                and route.protection is Protection.PRIVATE_LOCAL
            ):
                return index
        return None

    def prepare(
        self,
        routes: Sequence[Route],
        contract: ncp.Contract,
        key: bytes | None,
        connect: Callable[[int], ncp.Channel],
        *,
        timeout: float,
    ) -> ncp.Client:
        """Construct one unopened client. Provide a fresh channel for the selected endpoint only."""
        if type(timeout) not in (int, float) or not 0 < timeout <= threading.TIMEOUT_MAX:
            raise ValueError("expected a positive finite timeout in seconds")
        if (check_key(key) is None) != (self.credential is None):
            raise ValueError("frame credentials do not match the policy")
        offers = tuple(routes)
        index = self.select(offers)
        if index is None:
            raise ConnectionError("no eligible route")
        channel = connect(index)
        try:
            if channel.lossy is not (offers[index].transport is Transport.ZENOH):
                raise ValueError("unexpected retry semantics")
            return ncp.Client(channel, contract, key=key, bound=self.bound, timeout=timeout, retries=0)
        except BaseException:
            channel.close()
            raise
