"""One process, kernel and main thread. Run via run.py, never in the controller."""

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import threading

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2] / "python"), str(HERE.parent / "harness")]

import ncp
import networks7
import numpy as np

MODELS = ("precise", "brunel_stdp")
CELLS = 128
TICKS = 100
CONTRACT = ncp.Contract.load(HERE / "contract.json")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def exact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def config(model, seed, threads):
    require(model in MODELS and threads in (1, 2) and 0 < seed < 2**31, "kernel config")
    return dict(model=model, seed=seed, threads=threads, cells=CELLS, ticks=TICKS, interval_ms=1)


class Setup:
    def __init__(self, nest, spec, log):
        require(nest.__version__ == os.environ["EXPECTED_NEST"]
                and nest.build_info["threads_model"] == "openmp", "NEST build")
        self.nest, self.spec, self.log = nest, spec, log
        self.config_json = exact(spec)

    def build(self):
        nest, spec = self.nest, self.spec
        require(threading.current_thread() is threading.main_thread(), "owner thread")
        networks7.configure(nest, spec["threads"], spec["seed"])
        require(nest.local_num_threads == spec["threads"] == nest.total_num_virtual_procs
                and nest.rng_seed == spec["seed"] and nest.resolution == 0.1, "kernel setup")
        cells, recorder, meter = networks7.build(nest, spec["model"], CELLS, 1.0)
        require(int(cells[0].global_id) == 1 and len(cells) == CELLS, "neuron IDs")
        # The original builder connects only the first twenty neurons to this meter.
        nest.Connect(meter, cells[networks7.VM_NEURONS:])
        return recorder, meter

    def mark(self, phase, tick, session, opening, seq, request):
        require(threading.current_thread() is threading.main_thread(), "foreign thread")
        record = dict(phase=phase, tick=tick, session=session, opening=opening, seq=seq,
                      request=request, time_ms=self.nest.biological_time, pid=os.getpid(),
                      thread=threading.get_native_id(), model=self.spec["model"])
        print(exact(record), file=self.log, flush=True)


def read(nest, devices):
    recorder, meter = devices
    events = networks7.events(recorder, meter)
    require(len(events["senders"]) == nest.GetKernelStatus("local_spike_counter"), "spike counter")
    result = {}
    for name, _, dtype in networks7.ARRAYS:
        column = np.asarray(events[name])
        require(column.ndim == 1, "device rank")
        if dtype == "<f8":
            require(column.dtype == dtype and np.isfinite(column).all(), "device value")
        elif column.size:
            require(column.dtype.kind in "iu" and column.min() >= 0
                    and column.max() <= np.iinfo(dtype).max, "device index")
        result[name] = np.ascontiguousarray(column, dtype=dtype)
    networks7.clear(*devices)
    return result


def direct(setup, path, whole):
    devices = setup.build()
    with path.open("xb") as out:
        for _ in range(1 if whole else TICKS):
            setup.nest.Simulate(float(TICKS) if whole else 1.0)
            for column in read(setup.nest, devices).values():
                out.write(struct.pack("<I", len(column)))
                out.write(column.tobytes())
    require(setup.nest.biological_time == TICKS, "simulation time")


class PythonOwner:
    def __init__(self, setup):
        self.setup = setup
        self.tick = None
        self.devices = None

    def validate(self, req):
        if req.op == "prepare":
            body = dict(opening=req.nonce, config=self.setup.spec)
            allowed = self.devices is None
        else:
            tick = req.body.get("tick") if type(req.body) is dict else None
            if type(tick) is not int or not (0 <= tick < TICKS if req.op == "step" else tick == TICKS):
                raise ncp.Declined("invalid tick")
            body = dict(opening=req.nonce, model=self.setup.spec["model"], tick=tick)
            allowed = tick == self.tick
        if req.arrays or exact(req.body) != exact(body):
            raise ncp.Declined("expected exact configuration, opening and tick")
        if not allowed:
            raise ncp.Declined("operation or tick out of order", code="conflict", reason="nest.phase")

    def execute(self, req):
        if req.op == "prepare":
            self.devices = self.setup.build()
            self.tick = 0
            return req.body
        if req.op == "finish":
            self.tick = None
            return req.body
        args = self.tick, req.session, req.nonce, req.seq, req.identity
        self.setup.mark("start", *args)
        self.setup.nest.Simulate(1.0)
        self.setup.mark("return", *args)
        events = read(self.setup.nest, self.devices)
        self.tick += 1
        return {**req.body, **events}


def extension(path):
    loader = importlib.machinery.ExtensionFileLoader("nest_owner", str(path))
    spec = importlib.util.spec_from_file_location("nest_owner", path, loader=loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def main(arm, model, seed, threads, output, library):
    # Reserve a pipe for frames before importing NEST. A native banner is not a frame.
    frames = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    import nest

    spec = config(model, int(seed), int(threads))
    if arm in ("whole", "stepped"):
        os.close(frames)
        direct(Setup(nest, spec, None), Path(output), arm == "whole")
        return
    with Path(output).open("x") as log:
        setup = Setup(nest, spec, log)
        if arm == "rust":
            with os.fdopen(frames, "wb", buffering=0) as out:
                extension(library).serve(setup, out)
        else:
            require(arm == "python", "arm")
            owner = ncp.Owner(CONTRACT, PythonOwner(setup))
            reason = ncp.serve(owner, ncp.StreamChannel.from_fds(0, frames))
            require(reason == "closed", reason)
        require(nest.biological_time == TICKS, "final owner time")


if __name__ == "__main__":
    main(*sys.argv[1:])
