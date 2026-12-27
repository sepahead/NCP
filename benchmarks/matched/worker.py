"""One side of one local trial. Not a general-purpose NCP binding."""

from __future__ import annotations

import hashlib
import json
import socket
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "equivalent-baseline/harness/python"))
import ncp
from diy_protocol import DiyClient, DiyOwner, seal_sha256, unseal_sha256

HERE = Path(__file__).resolve().parent
BOUND = 65536
HOST = "127.0.0.1"
METHOD = "/bench.World/Step"
KEY = "bench/world/step"
CONTRACT = ncp.Contract.from_bytes((HERE / "world.json").read_bytes())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def matches(body, expected):
    # In Python, [True, 1.0] == [1, 1]. Do not accept that substitution.
    return type(body) is list and body == expected and all(type(x) is int for x in body)


class World:
    def __init__(self, job):
        self.tick = 0
        self.state = self.seed = job["seed"]
        self.inputs = job["inputs"]
        self.outputs = job["outputs"]

    def check(self, body):
        start = self.seed + self.tick
        expected = [self.tick, *range(start, start + self.inputs)]
        require(matches(body, expected), "input mismatch")

    def apply(self, body):
        self.state += sum(body[1:])
        self.tick += 1
        return [body[0], *(self.state + i * self.tick for i in range(1, self.outputs + 1))]

    def step(self, body):
        self.check(body)
        return self.apply(body)

    def validate(self, request):
        self.check(request.body)

    def execute(self, request):
        return self.apply(request.body)


def pack(body):
    return seal_sha256(json.dumps(body, separators=(",", ":")).encode())


def unpack(data):
    return json.loads(unseal_sha256(data)[0])


def responder(layer, world):
    if layer == "direct":
        return world.step
    if layer == "sha":
        return lambda data: pack(world.step(unpack(data)))
    if layer == "diy":
        return DiyOwner(lambda body: (world.step(body), b"")).handle
    if layer == "checked":
        from ncp.calls import CheckedOwner

        return ncp.Owner(CONTRACT, CheckedOwner(lambda req: world.step(req.body), max_lease_ms=60000)).handle
    require(layer == "sdk", "layer")
    return ncp.Owner(CONTRACT, world).handle


class Channel:
    local = False
    lossy = False

    def __init__(self, exchange):
        self.exchange = exchange

    def send(self, frame):
        self.reply = self.exchange(frame)

    def receive(self, bound, timeout=None):
        expected = 12 + ncp.frame.remaining_length(self.reply, bound)
        require(len(self.reply) == expected, "frame size")
        return self.reply

    def close(self):
        pass  # carrier lifetime belongs to the outer context


@contextmanager
def caller(layer, exchange):
    if layer == "direct":
        yield exchange
    elif layer == "sha":
        yield lambda body: unpack(exchange(pack(body)))
    elif layer == "diy":
        client = DiyClient(exchange)

        def checked(op, body):
            verdict, result, binary = client.exchange(op, body)
            require(verdict == "YES" and not binary, "DIY exchange")
            return result

        checked("open", {})
        yield lambda body: checked("spikes", body)
        checked("close", {})
    elif layer == "checked":
        from ncp.calls import CallStream

        with CallStream(Channel(exchange), CONTRACT, lease_ms=60000, max_calls=1, max_bytes=1 << 20) as stream:

            def call(body):
                ticket = stream.queue.submit("step", body)
                got = stream.advance()
                require(got.ticket == ticket and got.error is None, "checked call")
                return got.result.body

            yield call
    else:
        require(layer == "sdk", "layer")
        with ncp.Client(Channel(exchange), CONTRACT, bound=BOUND) as client:
            yield lambda body: client.call("step", body).body


def send(sock, data):
    sock.sendall(struct.pack(">I", len(data)) + data)


def recv(sock):
    header = sock.recv(4, socket.MSG_WAITALL)
    require(len(header) == 4, "short header")
    size = int.from_bytes(header, "big")
    require(0 < size <= BOUND, "message bound")
    data = sock.recv(size, socket.MSG_WAITALL)
    require(len(data) == size, "short message")
    return data


def zenoh_config(listen, connect=None):
    import zenoh

    cfg = zenoh.Config()
    for key, value in {
        "mode": "peer",
        "listen/endpoints": listen,
        "connect/endpoints": connect or [],
        "scouting/multicast/enabled": False,
        "scouting/gossip/enabled": False,
    }.items():
        cfg.insert_json5(key, json.dumps(value))
    return cfg


def ready(endpoint):
    print(endpoint, flush=True)


def serve(job, respond):
    link = job["carrier"]
    messages = job["warmup"] + job["calls"] + (0 if job["layer"] == "sha" else 2)
    if link == "tcp":
        with socket.socket() as listener:
            listener.bind((HOST, 0))
            listener.listen(1)
            ready(listener.getsockname()[1])
            with listener.accept()[0] as sock:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                for _ in range(messages):
                    send(sock, respond(recv(sock)))
    elif link == "zmq":
        import zmq

        with zmq.Context() as ctx, ctx.socket(zmq.REP) as sock:
            sock.maxmsgsize = BOUND
            ready(sock.bind_to_random_port(f"tcp://{HOST}"))
            for _ in range(messages):
                sock.send(respond(sock.recv()))
    elif link == "grpc":
        import grpc

        handler = grpc.unary_unary_rpc_method_handler(lambda data, context: respond(data))
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = grpc.server(pool, options=[("grpc.max_receive_message_length", BOUND)])
            server.add_generic_rpc_handlers(
                (grpc.method_handlers_generic_handler("bench.World", {"Step": handler}),)
            )
            port = server.add_insecure_port(f"{HOST}:0")
            server.start()
            ready(port)
            sys.stdin.read()  # parent closes after client exit
            server.stop(None).wait()
    elif link == "zenoh":
        import zenoh

        # SessionInfo does not return the assigned listen port. Reserve a port
        # briefly; a conflicting bind is a failed trial, not a silent retry.
        with socket.socket() as listener:
            listener.bind((HOST, 0))
            endpoint = f"tcp/{HOST}:{listener.getsockname()[1]}"
        with zenoh.open(zenoh_config([endpoint])) as session:
            with session.declare_queryable(KEY, lambda q: q.reply(KEY, respond(q.payload.to_bytes()))):
                ready(endpoint)
                sys.stdin.read()
    else:
        raise ValueError("server carrier")


@contextmanager
def connect(job, endpoint, world):
    link = job["carrier"]
    if link == "local":
        yield responder(job["layer"], world)
    elif link == "tcp":
        with socket.create_connection((HOST, int(endpoint))) as sock:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

            def exchange(data):
                send(sock, data)
                return recv(sock)

            yield exchange
    elif link == "grpc":
        import grpc

        with grpc.insecure_channel(
            f"{HOST}:{int(endpoint)}",
            options=[("grpc.enable_retries", 0), ("grpc.max_receive_message_length", BOUND)],
        ) as channel:
            grpc.channel_ready_future(channel).result(timeout=10)
            yield channel.unary_unary(METHOD)
    elif link == "zmq":
        import zmq

        with zmq.Context() as ctx, ctx.socket(zmq.REQ) as sock:
            sock.maxmsgsize = BOUND
            sock.connect(f"tcp://{HOST}:{int(endpoint)}")

            def exchange(data):
                sock.send(data)
                return sock.recv()

            yield exchange
    elif link == "zenoh":
        import zenoh

        require(endpoint.startswith(f"tcp/{HOST}:"), "loopback only")
        with (
            zenoh.open(zenoh_config([], [endpoint])) as session,
            session.declare_querier(KEY, timeout=5.0) as query,
        ):
            deadline = time.monotonic() + 10
            while not query.matching_status.matching:
                require(time.monotonic() < deadline, "Zenoh match timeout")
                time.sleep(0.01)

            def exchange(data):
                reply = query.get(payload=data).recv()
                require(reply.ok is not None, "Zenoh reply")
                return reply.ok.payload.to_bytes()

            yield exchange
    else:
        raise ValueError("client carrier")


def measure(call, pairs, warmup):
    samples = []
    observed = []
    for tick, (request, expected) in enumerate(pairs):
        if tick == warmup:
            begin = time.perf_counter_ns()
        start = time.perf_counter_ns()
        reply = call(request)
        if not matches(reply, expected):
            raise ValueError(f"reply mismatch at tick {tick}")
        duration = time.perf_counter_ns() - start
        if tick >= warmup:
            samples.append(duration)
        observed.append(reply)
    elapsed = time.perf_counter_ns() - begin
    digest = hashlib.sha256()
    for reply in observed:
        digest.update(struct.pack(f"<{len(reply)}Q", *reply))
    return dict(checked=len(observed), digest=digest.hexdigest(), samples_ns=samples, elapsed_ns=elapsed)


if __name__ == "__main__":
    role, spec, arg = sys.argv[1:]
    job = json.loads(spec)
    if job["study"] == "spikes":
        import spikes

        require(spikes.common.SEALED == job["layer"].endswith("-sha"), "control integrity mode")
        if role == "server":
            spikes.serve(job)
        else:
            with spikes.caller(job, arg) as step:
                print(json.dumps(measure(step, json.load(sys.stdin), job["warmup"])))
        raise SystemExit(0)
    if job["study"] == "graph":
        import graph

        with graph.caller(job) as step:
            print(json.dumps(measure(step, json.load(sys.stdin), job["warmup"])))
        raise SystemExit(0)
    world = World(job)
    if role == "server":
        serve(job, responder(job["layer"], world))
    else:
        pairs = json.load(sys.stdin)
        with connect(job, arg, world) as transport, caller(job["layer"], transport) as step:
            result = measure(step, pairs, job["warmup"])
        print(json.dumps(result))
    if role == "server" or job["carrier"] == "local":
        require(world.tick == job["calls"] + job["warmup"], "transition count")
