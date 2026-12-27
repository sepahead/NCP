"""Local scheduling for coupled simulations, not a wire profile or a transaction.

Register exactly one Owner for each independent mutable simulator. An adapter must own
its state exclusively, bound its own waits, check replies against the actual session and
observation window, and never wait for another callback in the same graph. The scheduler
cannot detect hidden aliases, undo a start, or fence other processes. See the topology lab.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum, auto
from threading import Event, Lock
from typing import Self

from .frame import MAX_INTEGER
from .messages import Executed, is_identity, is_name


@dataclass(frozen=True, slots=True)
class Port:
    """A population or one neuron in it. Names are local to the kernel."""

    network: str
    population: str
    neuron: int | None = None


@dataclass(frozen=True, slots=True)
class Route:
    """One edge to a part (or a whole body) in a world."""

    kernel: str
    port: Port
    world: str
    part: str


@dataclass(frozen=True, slots=True)
class Stamp:
    """Advance to tick * tick_us. Report counts for (start_us, end_us]."""

    run: str
    tick: int
    tick_us: int
    owner: str
    lag_us: int = 0

    @property
    def start_us(self) -> int:
        return max(0, self.end_us - self.tick_us)

    @property
    def end_us(self) -> int:
        return self.tick * self.tick_us - self.lag_us


@dataclass(frozen=True, slots=True)
class Receipt:
    """One checked response. Kernels return one count per routed port, worlds none."""

    stamp: Stamp
    identity: str
    counts: tuple[tuple[Port, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Contribution:
    """Retain source provenance through fan-out and fan-in."""

    route: Route
    source: Stamp
    identity: str
    count: int


class Failure(Enum):
    """Knowledge about an owner operation, not necessarily its physical effect."""

    NOT_STARTED = auto()
    STARTED_WITHOUT_OUTPUT = auto()
    UNKNOWN = auto()
    INVALID = auto()  # Unusable evidence. Do not infer non-execution.

    @classmethod
    def from_execution(cls, verdict: Executed) -> Self:
        """Translate one failed NCP call, only if it is the sole operation that can advance this owner."""
        if verdict is Executed.NO:
            return cls.NOT_STARTED
        if verdict is Executed.YES:
            return cls.STARTED_WITHOUT_OUTPUT
        return cls.UNKNOWN


@dataclass(frozen=True, slots=True)
class Outcome:
    """None means the scheduler skipped this owner. A failure is not a receipt."""

    stamp: Stamp
    result: Receipt | Failure | None


@dataclass(frozen=True, slots=True)
class Report:
    """All owners in registration order, kernels first. Partial results are evidence only."""

    outcomes: tuple[Outcome, ...]

    @property
    def complete(self) -> bool:
        return bool(self.outcomes) and all(type(o.result) is Receipt for o in self.outcomes)


Advance = Callable[[Stamp, tuple[Contribution, ...]], Receipt | Failure]


class Owner:
    """Single-use registration. Combine all networks or parts of one simulator here."""

    def __init__(self, name: str, advance: Advance, *, lag_us: int = 0) -> None:
        if not is_name(name) or not callable(advance) or type(lag_us) is not int or lag_us < 0:
            raise ValueError("invalid owner")
        self._name = name
        self._advance = advance
        self._lag = lag_us
        self._claimed = False


_claim = Lock()


def _port(port: Port) -> bool:
    return (
        type(port) is Port
        and is_name(port.network)
        and is_name(port.population)
        and (port.neuron is None or (type(port.neuron) is int and 0 <= port.neuron < 2**32))
    )


def _check(receipt: Receipt, stamp: Stamp, expected: set[Port]) -> bool:
    actual = receipt.stamp
    if not (
        type(actual) is Stamp
        and type(actual.tick) is int
        and type(actual.tick_us) is int
        and type(actual.lag_us) is int
        and type(actual.owner) is str
        and type(actual.run) is str
        and actual == stamp
        and is_identity(receipt.identity)
        and type(receipt.counts) is tuple
        and len(receipt.counts) == len(expected)
    ):
        return False
    seen: set[Port] = set()
    for pair in receipt.counts:
        if type(pair) is not tuple or len(pair) != 2:
            return False
        port, count = pair
        if not _port(port) or type(count) is not int or not 0 <= count < 2**32:
            return False
        seen.add(port)
    return seen == expected


def _invoke(owner: Owner, stamp: Stamp, inputs: tuple[Contribution, ...], ports: set[Port]) -> Receipt | Failure:
    try:
        result = owner._advance(stamp, inputs)
        if type(result) is Failure or (type(result) is Receipt and _check(result, stamp, ports)):
            return result
        return Failure.INVALID
    except Exception:
        # Even an error raised before a reply was decoded can follow a remote start.
        return Failure.UNKNOWN


class Topology:
    """Run kernels, then worlds, in bounded waves. Close after use or use a with block.

    The plan is ordered. Do not use sets. Workers can move between calls. All results
    in one wave settle before the next wave. Any failure fences this run permanently.
    """

    def __init__(
        self,
        run: str,
        tick_us: int,
        routes: Sequence[Route],
        kernels: Sequence[Owner],
        worlds: Sequence[Owner],
        *,
        workers: int = 1,
    ) -> None:
        if type(run) is not str or not 1 <= len(run.encode()) <= 256:
            raise ValueError("invalid run identity")
        if type(tick_us) is not int or not 1 <= tick_us <= MAX_INTEGER:
            raise ValueError("invalid tick duration")
        if type(workers) is not int or not 1 <= workers <= 64:
            raise ValueError("workers must be in 1..64")
        if any(not isinstance(items, Sequence) for items in (routes, kernels, worlds)):
            raise ValueError("use ordered sequences")
        self._kernels, self._worlds = tuple(kernels), tuple(worlds)
        owners = self._kernels + self._worlds
        if not self._kernels or not self._worlds or any(type(o) is not Owner for o in owners):
            raise ValueError("register kernel and world owners")
        if len({o._name for o in owners}) != len(owners):
            raise ValueError("one registration per mutable owner")
        # Catch accidental aliasing, including two references to the same bound method.
        keys = {id(getattr(o._advance, "__self__", o._advance)) for o in owners}
        if len(keys) != len(owners):
            raise ValueError("shared callback: combine the routes under one owner")
        if any(o._lag >= tick_us for o in self._kernels) or any(o._lag for o in self._worlds):
            raise ValueError("only a kernel can lag, by less than one tick")
        self._ports: dict[str, set[Port]] = {o._name: set() for o in owners}
        self._inputs: dict[str, list[Route]] = {o._name: [] for o in self._worlds}
        seen: set[Route] = set()
        for edge in routes:
            if (
                type(edge) is not Route
                or not _port(edge.port)
                or not is_name(edge.part)
                or not is_name(edge.kernel)
                or not is_name(edge.world)
                or edge.kernel not in self._ports
                or edge.kernel in self._inputs
                or edge.world not in self._inputs
                or edge in seen
            ):
                raise ValueError("invalid or duplicate route")
            self._ports[edge.kernel].add(edge.port)
            self._inputs[edge.world].append(edge)
            seen.add(edge)
        if not all(self._ports[o._name] for o in self._kernels) or not all(self._inputs.values()):
            raise ValueError("each registered owner needs a route")
        self._run, self._tick_us = run, tick_us
        self._width = min(workers, max(len(self._kernels), len(self._worlds)))
        self._gate = Lock()
        self._next: int | None = 1
        self._pool = ThreadPoolExecutor(max_workers=self._width, thread_name_prefix="ncp-topology")
        # submit() can enqueue a job before it tries to create a thread. Reserve the workers
        # with inert jobs so a thread creation failure cannot leave a simulator job queued.
        ready = Event()
        try:
            try:
                for _ in range(self._width):
                    self._pool.submit(ready.wait)
            finally:
                ready.set()
            with _claim:
                if any(o._claimed for o in owners):
                    raise ValueError("owner already registered")
                for owner in owners:
                    owner._claimed = True
        except BaseException:
            self._pool.shutdown()
            raise

    def step(self, tick: int) -> Report:
        """Advance one tick. Wrong ticks and competing calls fail before dispatch."""
        if not self._gate.acquire(blocking=False):
            raise RuntimeError("step in progress")
        try:
            if self._next is None:
                raise RuntimeError("topology fenced or closed")
            if type(tick) is not int or tick != self._next or tick > MAX_INTEGER // self._tick_us:
                raise ValueError("unexpected tick or clock exhausted")
            # An interruption or a worker launch failure must not reopen this tick.
            self._next = None
            report = self._advance(tick)
            if report.complete:
                self._next = tick + 1
            return report
        finally:
            self._gate.release()

    def _advance(self, tick: int) -> Report:
        results: list[Outcome] = []
        samples: dict[tuple[str, Port], tuple[Stamp, str, int]] = {}
        stopped = False
        for phase in (self._kernels, self._worlds):
            for first in range(0, len(phase), self._width):
                pending = []
                for owner in phase[first : first + self._width]:
                    name = owner._name
                    stamp = Stamp(self._run, tick, self._tick_us, name, owner._lag)
                    if stopped:
                        results.append(Outcome(stamp, None))
                        continue
                    batch = tuple(Contribution(e, *samples[e.kernel, e.port]) for e in self._inputs.get(name, ()))
                    future = self._pool.submit(_invoke, owner, stamp, batch, self._ports[name])
                    pending.append((stamp, future))
                for stamp, future in pending:
                    result = future.result()
                    results.append(Outcome(stamp, result))
                    if isinstance(result, Receipt):
                        for port, count in result.counts:
                            samples[stamp.owner, port] = (stamp, result.identity, count)
                    else:
                        stopped = True
        return Report(tuple(results))

    def close(self) -> None:
        """Join workers. Closing does not cancel an admitted step or close external sessions."""
        if not self._gate.acquire(blocking=False):
            raise RuntimeError("step in progress")
        try:
            self._next = None
            self._pool.shutdown()
        finally:
            self._gate.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
