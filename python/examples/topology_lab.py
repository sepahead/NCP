"""Offline Engram NEST → local reducer → CREBAIN simulation. See topology.md.

The direct and scheduled runs share the same adapters. This checks routing and the
visible state at each step. It does not cross-check the simulator implementations.
"""

import argparse
import os
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

import engram_ncp2_nest as engram
from engram_ncp2_nest.contract import (
    decode_observation,
    decode_prepared,
    decode_terminal,
    encode_finish,
    encode_plan,
    encode_step,
)

import ncp
from ncp.topology import Contribution, Failure, Owner, Port, Receipt, Route, Stamp, Topology

TICK_US = 20_000
PORTS = (Port("net", "drive"), Port("net", "brake"))
PARTS = ("alpha.x", "alpha.y")
MIX = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"lab.reducer","version":"1","operations":{"mix":{}},"streams":{}}'
)


def check(success, detail):
    if not success:
        raise ValueError(detail)


class Reducer:
    """One controller proposal for one drone. No simulator state or hardware access."""

    def validate(self, request):
        if request.op != "mix" or not request.body["rows"]:
            raise ncp.Declined("missing inputs")

    def execute(self, request):
        b = request.body
        # Synthetic policy, not a flight controller. The order sets each channel's weight.
        acceleration = []
        for axis, part in enumerate(PARTS):
            drive = sum((i + 1) * row["count"] for i, row in enumerate(b["rows"]) if row["part"] == part)
            acceleration.append(max(-5.0, min(5.0, drive / 100 - b["velocity_mps"][axis])) + 0.0)
        return {"tick": b["tick"], "state": b["state"], "acceleration_mps2": [*acceleration, 0.0]}


class DropSecond:
    """Hide a successful step after the tap recorded it but before the client saw it."""

    local = True
    lossy = False

    def __init__(self, channel):
        self.send, self.receive_frame, self.close = channel.send, channel.receive, channel.close
        self.hidden_request = None

    def receive(self, bound, timeout=None):
        frame = self.receive_frame(bound, timeout)
        message = ncp.decode(frame, bound).message
        if message["outcome"] == "ok" and message["body"].get("observation", {}).get("tick_index") == 2:
            self.hidden_request = message["request"]
            raise TimeoutError("hide the second body reply")
        return frame


class Kernel:
    def __init__(self, name, client, steps, index, options):
        self.name, self.client = name, client
        self.plan = engram.Plan(
            (engram.Population("drive", 4 + index), engram.Population("brake", 2)),
            step_us=TICK_US,
            steps=steps,
            seed=index + 1,
        )
        prepared = decode_prepared(client.call("prepare", encode_plan(self.plan)).body, **options)
        check(prepared.plan == self.plan, "wrong prepared network")
        self.native_version = prepared.native_version
        self.observations = []

    def step(self, stamp, inputs):
        check(not inputs and stamp.owner == self.name, "wrong kernel")
        currents = (engram.Current("drive", 1000.0 + self.feedback), engram.Current("brake", 500.0))
        start = (stamp.tick - 1) * TICK_US
        result = self.client.call("step", encode_step(engram.Step(start, TICK_US, currents)))
        obs = decode_observation(result.body)
        check((obs.executed_start_us, obs.executed_end_us) == (start, start + TICK_US), "wrong execution window")
        check((obs.completed_start_us, obs.completed_end_us) == (stamp.start_us, stamp.end_us), "wrong watermark")
        check(obs.status == "complete" and all(r.count is not None for r in obs.readings), "pending is not zero")
        check([(r.name, r.size) for r in obs.readings] == [(p.name, p.size) for p in self.plan.populations], "roster")
        self.observations.append(obs)
        return Receipt(stamp, result.identity, tuple((p, r.count) for p, r in zip(PORTS, obs.readings, strict=True)))

    def finish(self):
        end = self.plan.steps * TICK_US
        terminal = decode_terminal(self.client.call("finish", encode_finish(engram.Finish(end))).body)
        check(terminal.steps == self.plan.steps and terminal.executed_end_us == end, "wrong neural horizon")
        check(terminal.unread_tail_us == engram.DELAY_US, "wrong unread tail")
        return self.observations, terminal


class World:
    def __init__(self, name, client, reducer, steps, index):
        self.name, self.client, self.reducer, self.steps = name, client, reducer, steps
        body = {
            "drone_ids": ["alpha"],
            "tick_ms": TICK_US // 1000,
            "planned_steps": steps,
            "initial_position_m": [10.0 * index, 5.0, 20.0],
            "initial_velocity_mps": [1.0, 0.0, 0.0],
            "sensor_variance_m2": [0.04] * 3,
        }
        self.states = [client.call("prepare", body).body]
        self.commands = []
        self.ended = None

    @property
    def observation(self):
        return self.states[-1]["observation"]

    def step(self, stamp, inputs):
        obs = self.observation
        check(stamp.owner == self.name and obs["tick_index"] == stamp.tick - 1, "stale world")
        digest = obs["state_digest"]
        rows = [
            {
                "owner": item.source.owner,
                "population": item.route.port.population,
                "part": item.route.part,
                "count": item.count,
                "response": item.identity,
                "completed_end_us": item.source.end_us,
            }
            for item in inputs
        ]
        action = self.reducer.call(
            "mix", {"tick": stamp.tick, "state": digest, "velocity_mps": obs["velocity_mps"], "rows": rows}
        )
        check((action.body["tick"], action.body["state"]) == (stamp.tick, digest), "stale proposal")
        command = action.body["acceleration_mps2"]
        try:
            result = self.client.call(
                "step",
                {
                    "tick_index": stamp.tick,
                    "source_state_digest": digest,
                    "actuator_intent_acceleration_mps2": command,
                    "proposals": [{"response": action.identity, "drone_ids": ["alpha"]}],
                },
            )
        except ncp.Ended as error:
            self.ended = error
            return Failure.from_execution(error.executed)
        check(result.body["observation"]["tick_index"] == stamp.tick, "missing world tick")
        self.states.append(result.body)
        self.commands.append(command)
        return Receipt(stamp, result.identity)

    def finish(self):
        body = self.client.call("finish", {"completed_steps": self.steps}).body
        check(body["completed_steps"] == self.steps, "wrong world horizon")
        return self.states, self.commands, body


def direct(run, tick, kernels, worlds):
    """Serial reference: explicitly visit every source for each world, without a route table."""
    replies = [k.step(Stamp(run, tick, TICK_US, k.name, engram.DELAY_US), ()) for k in kernels]
    for w in worlds:
        inputs = []
        for r in reversed(replies):
            for port, count in r.counts:
                route = Route(r.stamp.owner, port, w.name, "alpha.x" if port.population == "drive" else "alpha.y")
                inputs.append(Contribution(route, r.stamp, r.identity, count))
        result = w.step(Stamp(run, tick, TICK_US, w.name), tuple(inputs))
        check(isinstance(result, Receipt), result)


def verify_links(args, run, paths, dropped):
    """Check this fixture's exact schedule and cross-session links, not just the individual files."""
    check(len(paths) == args.kernels + 2 * args.worlds, "missing transcripts")
    steps = 2 if dropped else args.steps
    calls = {}
    for name, path in paths.items():
        report = ncp.verify_transcript(path)
        check(report.ok and report.closed and report.chain_ok and len(report.sessions) == 1, report)
        frames = [ncp.decode(r.frame, ncp.DEFAULT_BOUND) for r in ncp.transcript.read(path).records]
        ops = ["mix"] * steps if name.startswith("m") else ["prepare", *(["step"] * steps)]
        if not dropped and not name.startswith("m"):
            ops.append("finish")
        if not dropped or name != "w1":
            ops.append("close")
        check([f.message["op"] for f in frames[::2]] == ["open", *ops], "wrong schedule")
        check(frames[0].message["body"]["run"] == run, "wrong opening")
        for req, rep in zip(frames[::2], frames[1::2], strict=True):
            check(rep.message["request"] == req.identity and rep.message["outcome"] == "ok", "unanswered call")
        calls[name] = list(zip(frames[2::2], frames[3::2], strict=True))
    for tick in range(1, steps + 1):
        expected = []
        for i in reversed(range(args.kernels)):
            _, reply = calls[f"k{i}"][tick]
            obs = decode_observation(reply.message["body"])
            for reading in obs.readings:
                expected.append(
                    {
                        "owner": f"k{i}",
                        "population": reading.name,
                        "part": "alpha.x" if reading.name == "drive" else "alpha.y",
                        "count": reading.count,
                        "response": reply.identity,
                        "completed_end_us": obs.completed_end_us,
                    }
                )
        for j in range(args.worlds):
            mix, proposal = calls[f"m{j}"][tick - 1]
            before = calls[f"w{j}"][tick - 1][1].message["body"]["observation"]
            command = calls[f"w{j}"][tick][0].message["body"]
            check(mix.message["body"]["rows"] == expected, "wrong source channel or order")
            check(mix.message["body"]["state"] == before["state_digest"] == command["source_state_digest"], "state")
            check(command["tick_index"] == proposal.message["body"]["tick"] == tick, "stale action")
            check(command["proposals"] == [{"response": proposal.identity, "drone_ids": ["alpha"]}], "wrong proposal")
            check(
                command["actuator_intent_acceleration_mps2"] == proposal.message["body"]["acceleration_mps2"], "action"
            )


def simulate(args, scheduled, directory, *, dropped=False):
    run = str(uuid.uuid4())
    paths, children, services = {}, [], []
    env = {
        "PATH": os.pathsep.join((str(Path(sys.executable).parent), os.defpath)),
        "HOME": str(directory),  # MPI-enabled NEST needs a home, not the user's files.
        "LANG": "C",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "PYTHONPATH": os.pathsep.join(str(Path(pkg.__file__).resolve().parents[1]) for pkg in (ncp, engram)),
        "PYNEST_QUIET": "1",
    }
    with ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=args.worlds))

        def connect(name, contract, command=None):
            path = directory / f"{run}-{name}.ncpt"
            paths[name] = path
            tap = stack.enter_context(ncp.Tap(path, recorder="topology-lab"))
            if command is None:
                local, service = ncp.channel_pair(capacity=1)
                services.append(pool.submit(ncp.serve_channel, ncp.Owner(MIX, Reducer()), service))
                channel = ncp.TappedChannel(local, tap)
            else:
                channel = ncp.spawn(command, env=env, tap=tap)
                children.append(channel)
                if dropped and name == "w1":
                    channel = DropSecond(channel)
            return stack.enter_context(ncp.Client(channel, contract, run=run, retries=0, timeout=30))

        cmd = [sys.executable, "-P", "-s", "-B", "-m", "engram_ncp2_nest.service"]
        # No extra arguments on v1.0.0: the original package has no version selector.
        options = {}
        if args.engram_contract != "1.0.0":
            cmd.extend(["--contract-version", args.engram_contract])
            options["contract_version"] = args.engram_contract
        neural = engram.contract(**options)
        check(neural.version == args.engram_contract, "wrong Engram contract")
        kernels = [Kernel(f"k{i}", connect(f"k{i}", neural, cmd), args.steps, i, options) for i in range(args.kernels)]
        versions = {k.native_version for k in kernels}
        check(len(versions) == 1, "mixed NEST versions")
        runtime = f"Engram {neural.version} ({neural.identity}), NEST {kernels[0].native_version}"
        body = ncp.Contract.from_bytes((args.crate / "contracts/crebain.body.v1.json").read_bytes())
        worlds = [
            World(f"w{j}", connect(f"w{j}", body, [str(args.body)]), connect(f"m{j}", MIX), args.steps, j)
            for j in range(args.worlds)
        ]
        if scheduled:
            routes = [
                Route(k.name, p, w.name, part)
                for w in worlds
                for k in reversed(kernels)
                for p, part in zip(PORTS, PARTS, strict=True)
            ]
            graph = stack.enter_context(
                Topology(
                    run,
                    TICK_US,
                    routes,
                    [Owner(k.name, k.step, lag_us=engram.DELAY_US) for k in kernels],
                    [Owner(w.name, w.step) for w in worlds],
                    workers=2,
                )
            )
        for tick in range(1, args.steps + 1):
            # Only expose observations after a complete previous tick, including the first prepare barrier.
            feedback = min(100.0, abs(sum(w.observation["velocity_mps"][0] for w in worlds)))
            for kernel in kernels:
                kernel.feedback = feedback
            if scheduled:
                report = graph.step(tick)
                if dropped and tick == 2:
                    check(all(isinstance(o.result, Receipt) for o in report.outcomes[:-1]), report)
                    check(report.outcomes[-1].result is Failure.UNKNOWN, report)
                    error = worlds[1].ended
                    check(error and error.code == "local.timeout" and error.request, "failure did not follow a request")
                    check(error.request == worlds[1].client.channel.hidden_request, "loss on wrong request")
                    check([w.observation["tick_index"] for w in worlds] == [2, 1], "partial state was published")
                    for next_tick in (2, 3):
                        try:
                            graph.step(next_tick)
                        except RuntimeError as exc:
                            check("fenced" in str(exc), exc)
                        else:
                            raise ValueError("scheduler admitted another step")
                    break
                check(report.complete, report)
            else:
                direct(run, tick, kernels, worlds)
        outputs = None if dropped else [node.finish() for node in [*kernels, *worlds]]
    check(all(ch.returncode == 0 for ch in children), "child process failed")
    check(all(service.result() == "closed" for service in services), "reducer did not close")
    verify_links(args, run, paths, dropped)
    return runtime, outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crate", type=Path, required=True, help="CREBAIN ncp-simulation crate")
    parser.add_argument("--body", type=Path, required=True, help="built crebain-ncp-simulation binary")
    parser.add_argument("--engram-contract", choices=("1.0.0", "1.1.0"), default="1.0.0")
    parser.add_argument("--kernels", type=int, choices=(1, 2), default=2)
    parser.add_argument("--worlds", type=int, choices=(1, 2), default=2)
    parser.add_argument("--steps", type=int, choices=range(1, 17), default=8)
    parser.add_argument("--drop", action="store_true", help="also hide one real world reply at tick 2")
    args = parser.parse_args()
    if args.engram_contract == "1.1.0" and getattr(engram, "NEST_311_CONTRACT_VERSION", None) != "1.1.0":
        parser.error("the selected Engram package does not offer the NEST 3.11.0 contract")
    if args.drop and (args.worlds != 2 or args.steps < 2):
        parser.error("--drop needs two worlds and at least two planned steps")
    with tempfile.TemporaryDirectory() as root:
        runtime, reference = simulate(args, False, Path(root))
        scheduled = simulate(args, True, Path(root))
        check(scheduled == (runtime, reference), "serial and scheduled outputs differ")
        print(runtime)
        print(f"Kernels: {args.kernels}, worlds: {args.worlds}. All {args.steps} ticks match the serial reference.")
        print("terminal watermarks:", [terminal for _, terminal in reference[: args.kernels]])
        if args.drop:
            fault_runtime, _ = simulate(args, True, Path(root), dropped=True)
            check(runtime == fault_runtime, "different runtime for loss case")
            print("Tick 2: both worlds replied, the host accepted w0 but saw UNKNOWN for w1. No later admission.")


if __name__ == "__main__":
    main()
