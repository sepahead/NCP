"""Test-only endpoints. The runner supplies an isolated, read-only input tree."""

import hashlib
import importlib.metadata
import ipaddress
from pathlib import Path
import platform
import socket
import struct
import sys
import time

sys.path.insert(0, "/input")
from study import decode, digest, exact, require, schedule

import ncp
from ncp.calls import CallStream, CheckedOwner, Full
import ncp_zenoh as nz
import zenoh

ROOT = Path("/input")
SERVICE = "linux-local"
PORT = 29810
BOUND = 65536
CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"loop","version":"1","operations":{"step":{"ncp.schema":{"request":{"type":"array","items":{"type":"integer"}},"result":{"type":"array","items":{"type":"integer"}}}}},"streams":{}}'
)


class Trace:
    """Independently observe wire identities at both ends, including exact retries."""

    def __init__(self, job):
        self.job = job
        self.requests = hashlib.sha256()
        self.delivered = hashlib.sha256()
        self.steps = hashlib.sha256()
        self.seq = -1
        self.previous = self.last_request = self.last_reply = None
        self.session = self.nonce = None
        self.retries = []
        self.drops = []
        self.sends = self.receipts = 0

    def request(self, data):
        decoded = ncp.decode(data, BOUND)
        msg = decoded.message
        seq = msg["seq"]
        if self.session is None:
            self.session = msg["session"]
            require(seq == 0 and msg["body"]["run"] == self.job["name"], "opening")
        require(msg["session"] == self.session and msg["ack"] == self.previous, "chain")
        if seq == self.seq:
            require(data == self.last_request, "changed retry")
            self.retries.append(seq)
        else:
            require(seq == self.seq + 1, "order")
            if msg["op"] == "step":
                self.steps.update(bytes.fromhex(decoded.identity))
            self.last_reply = None
        self.seq, self.last_request = seq, data
        self.requests.update(bytes.fromhex(decoded.identity))
        self.sends += 1

    def response(self, data, *, at_owner=False):
        decoded = ncp.decode(data, BOUND)
        msg = decoded.message
        require(
            msg["session"] == self.session
            and msg["seq"] == self.seq
            and msg["outcome"] == "ok"
            and msg["request"] == ncp.identity(self.last_request),
            "wrong receipt",
        )
        if self.seq == 0:
            self.nonce = msg["body"]["nonce"]
        require(self.last_reply is None or data == self.last_reply, "different retained bytes")
        self.last_reply = data
        if at_owner and (
            (self.job["lost"] and self.seq == 4)
            or (self.job["link"] == "zenoh" and not self.job["lost"] and self.seq == 2 and not self.drops)
        ):
            self.drops.append(self.seq)
            return False
        self.previous = decoded.identity
        self.delivered.update(bytes.fromhex(decoded.identity))
        self.receipts += 1
        return True

    def report(self):
        return dict(
            name=self.job["name"],
            requests=self.requests.hexdigest(),
            delivered=self.delivered.hexdigest(),
            steps=self.steps.hexdigest(),
            sends=self.sends,
            receipts=self.receipts,
            retries=self.retries,
            session=self.session,
            nonce=self.nonce,
        )


class Kernel:
    def __init__(self, job):
        self.trace = Trace(job)
        self.entries = []
        self.state = job["seed"]
        self.starts = hashlib.sha256()
        self.outputs = hashlib.sha256()

    def step(self, request):
        self.entries.append(request.seq)
        self.starts.update(bytes.fromhex(request.identity))
        job = self.trace.job
        t = len(self.entries)
        require(
            request.seq == t and request.run == job["name"] and request.body == [t, job["seed"]], "kernel input"
        )
        self.state += sum(request.body)
        body = [t, self.state, self.state + t]
        self.outputs.update(struct.pack("<QQQ", *body))
        return body

    def owner(self):
        return ncp.Owner(CONTRACT, CheckedOwner(self.step, max_lease_ms=60000), max_bound=BOUND)

    def report(self):
        return dict(
            wire=self.trace.report(),
            drops=self.trace.drops,
            entries=self.entries,
            entry_digest=self.starts.hexdigest(),
            output_digest=self.outputs.hexdigest(),
        )


class Channel:
    local = False

    def __init__(self, channel, trace, at_owner=False):
        self.channel, self.trace, self.at_owner = channel, trace, at_owner
        self.lossy = channel.lossy

    def send(self, data):
        if not self.at_owner:
            self.trace.request(data)
        elif not self.trace.response(data, at_owner=True):
            raise ncp.ChannelClosed("planned omission before send")
        self.channel.send(data)

    def receive(self, *args):
        data = self.channel.receive(*args)
        if self.at_owner:
            self.trace.request(data)
        else:
            self.trace.response(data)
        return data

    def close(self):
        self.channel.close()


class FaultServer(nz.Server):
    """Drop after the real binding has run the owner, before publishing the reply."""

    def __init__(self, session, kernels):
        self.kernels = iter(kernels)
        self.traces = {}
        super().__init__(session, SERVICE, lambda: next(self.kernels).owner(), max_sessions=len(kernels))
        self.openings = iter(kernels)

    def _reply(self, query, response):
        if response is None:
            return super()._reply(query, None)
        raw = query.payload.to_bytes()
        sid = ncp.decode(raw, BOUND).message["session"]
        if sid not in self.traces:
            self.traces[sid] = next(self.openings).trace
        trace = self.traces[sid]
        trace.request(raw)
        super()._reply(query, response if trace.response(response, at_owner=True) else None)


def configuration(role, ip):
    owner = role == "owner"
    endpoints = dict(listen=[f"tls/{ip}:7447"]) if owner else dict(connect=["tls/ncp-owner:7447"])
    config = nz.secure_config(
        root_ca_certificate="/input/ca.pem",
        certificate="/input/cert.pem",
        private_key="/input/peer.key",
        **endpoints,
    )
    peer = "ncp-client" if owner else "ncp-owner"
    rules = [
        dict(id="requests", messages=["query"], flows=["ingress" if owner else "egress"]),
        dict(id="results", messages=["reply", "declare_queryable"], flows=["egress" if owner else "ingress"]),
    ]
    for rule in rules:
        rule.update(permission="allow", key_exprs=[nz.exchange_key(SERVICE)])
    config.insert_json5(
        "access_control",
        exact(
            dict(
                enabled=True,
                default_permission="deny",
                rules=rules,
                subjects=[dict(id="peer", cert_common_names=[peer])],
                policies=[dict(subjects=["peer"], rules=["requests", "results"])],
            )
        ),
    )
    for key in (
        "scouting/multicast/enabled",
        "scouting/gossip/enabled",
        "transport/unicast/compression/enabled",
        "transport/multicast/compression/enabled",
    ):
        require(decode(config.get_json(key)) is False, key)
    for key in (
        "access_control/enabled",
        "transport/link/tls/enable_mtls",
        "transport/link/tls/verify_name_on_connect",
    ):
        require(decode(config.get_json(key)) is True, key)
    return config


def owner(session, jobs, ip, meta):
    kernels = [Kernel(job) for job in jobs]
    with (
        socket.socket() as listener,
        FaultServer(session, [k for k in kernels if k.trace.job["link"] == "zenoh"]),
    ):
        listener.bind((ip, PORT))
        listener.listen(1)
        listener.settimeout(100)
        print(exact(dict(meta, phase="ready")), flush=True)
        for k in kernels:
            if k.trace.job["link"] == "tcp":
                with listener.accept()[0] as connection:
                    channel = Channel(ncp.StreamChannel.from_socket(connection), k.trace, True)
                    how = ncp.serve(k.owner(), channel, frame_timeout=10, idle_timeout=10)
                    require(how == ("lost" if k.trace.job["lost"] else "closed"), "server close")
    return [k.report() for k in kernels]


def client(session, job):
    trace = Trace(job)
    link = (
        nz.ZenohChannel(session, SERVICE)
        if job["link"] == "zenoh"
        else ncp.connect_tcp("ncp-owner", PORT, allow_remote=True)
    )
    stream = CallStream(
        Channel(link, trace),
        CONTRACT,
        lease_ms=60000,
        max_calls=2,
        max_bytes=4096,
        retries=1 if link.lossy else 0,
        bound=BOUND,
        timeout=1.0 if link.lossy else 5.0,
        run=job["name"],
    )
    q = stream.queue
    seed, n = job["seed"], job["steps"]
    outputs = hashlib.sha256()
    checked = unknown = 0
    terminal = "closed"
    with stream:
        require(stream.lease_ms == 60000, "lease")
        try:
            q.submit("step", [1, "wrong"])
        except ncp.UsageError:
            require(q.usage == (0, 0), "typed refusal")
        else:
            raise ValueError("wrong type accepted")
        pending = [q.submit("step", [t, seed]) for t in (1, 2)]
        try:
            q.submit("step", [3, seed])
        except Full:
            require(q.usage[0] == 2 and 0 < q.usage[1] <= 4096, "queue credit")
        else:
            raise ValueError("third ticket accepted")
        for t in range(1, n + 1):
            got = stream.advance()
            require(got.ticket is pending.pop(0) and got.ticket.ordinal == t, "ticket order")
            if job["lost"] and t == n:
                require(
                    got.executed == ncp.Executed.UNKNOWN
                    and got.result is None
                    and isinstance(got.error, ncp.Ended)
                    and got.error.request == ncp.identity(trace.last_request),
                    "unknown verdict",
                )
                terminal = got.error.code
                unknown += 1
                require(q.unsent == tuple(pending) and stream.advance() is None, "unsent suffix")
                break
            state = (t + 1) * seed + t * (t + 1) // 2
            require(
                got.error is None
                and got.executed == ncp.Executed.YES
                and got.result.seq == t
                and got.result.request == ncp.identity(trace.last_request)
                and got.result.identity == trace.previous
                and exact(got.result.body) == exact([t, state, state + t]),
                "step receipt",
            )
            checked += 1
            outputs.update(struct.pack("<QQQ", *got.result.body))
            if t + 2 <= n + int(job["lost"]):
                pending.append(q.submit("step", [t + 2, seed]))
    require(q.usage == (0, 0) and stream.cleanup_error is None, "terminal credit")
    return dict(
        wire=trace.report(),
        checked=checked,
        unknown=unknown,
        terminal=terminal,
        unsent=[ticket.ordinal for ticket in q.unsent],
        type_refusals=1,
        full=1,
        output_digest=outputs.hexdigest(),
    )


def main():
    role, run, mode = sys.argv[1:]
    plan = decode((ROOT / "plan.json").read_bytes())
    actual = {name: digest((ROOT / name).read_bytes()) for name in plan["files"]}
    require(actual == plan["files"] and digest(exact(actual).encode()) == plan["source"], "source mismatch")
    require(
        Path(ncp.__file__).resolve() == ROOT / "ncp/__init__.py"
        and Path(nz.__file__).resolve() == ROOT / "ncp_zenoh/__init__.py",
        "module origin",
    )
    require(run == plan["run"] and int(mode) == sys.flags.optimize, "mode or run")
    ip = socket.gethostbyname("ncp-owner")
    require(
        ipaddress.ip_address(ip).is_private and not ipaddress.ip_address(ip).is_loopback, "nonprivate address"
    )
    jobs = schedule(plan["pilot"])
    require(jobs == plan["order"], "plan")
    cfg = configuration(role, ip)
    meta = dict(
        role=role,
        optimize=sys.flags.optimize,
        python=platform.python_version(),
        system=platform.system(),
        kernel=platform.release(),
        machine=platform.machine(),
        source=plan["source"],
        plan_digest=digest(exact(plan).encode()),
        wheel=plan["wheel"],
        zenoh=importlib.metadata.version("eclipse-zenoh"),
        mtls=True,
        compression=False,
        discovery=False,
        acl=True,
        run=run,
    )
    with zenoh.open(cfg) as session:
        if role == "owner":
            cases = owner(session, jobs, ip, meta)
        else:
            with session.declare_querier(nz.exchange_key(SERVICE)) as query:
                limit = time.monotonic() + 10
                while not query.matching_status.matching:
                    require(time.monotonic() < limit, "no matching queryable")
                    time.sleep(0.01)
                cases = [client(session, job) for job in jobs]
    print(exact(dict(meta, phase="result", cases=cases)), flush=True)


if __name__ == "__main__":
    main()
