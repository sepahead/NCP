"""Write the six typed columns as separate records on each direct read or client reply."""

import json
from pathlib import Path
import struct
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "harness"
sys.path.insert(0, str(HARNESS))
import networks7

CONTRACT = HARNESS / "ncp2_contract.json"
COLUMNS = networks7.ARRAYS


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def put(output, data):
    output.write(struct.pack("<I", len(data)))
    output.write(data.tobytes())


def direct(spec, output, whole):
    import nest

    check(str(nest.__version__) == "3.10.0", "NEST version")
    threads, seed = spec["threads"], spec["seed"]
    networks7.configure(nest, threads, seed)
    check(nest.local_num_threads == threads and nest.rng_seed == seed, "kernel setup")
    interval = spec["delta_ms"]
    neurons, recorder, meter = networks7.build(nest, spec["network"], spec["n"], interval)
    check(int(neurons[0].global_id) == 1 and len(neurons) == spec["n"], "cell identifiers")
    duration = 2000 if whole else interval
    count = 2000 // duration
    spikes = samples = 0
    for _ in range(count):
        nest.Simulate(float(duration))
        recorded = recorder.get("events")
        voltage = meter.get("events")
        expected = int(nest.GetKernelStatus("local_spike_counter"))
        check(len(recorded["senders"]) == expected, "NEST spike counter")
        spikes += expected
        samples += len(voltage["V_m"])
        for events, field in ((recorded, "offsets"), (voltage, "V_m")):
            for name, dtype in (("senders", "<u4"), ("times", "<i8"), (field, "<f8")):
                data = np.asarray(events[name])
                if name in ("senders", "times"):
                    # NEST 3.10 returns an empty float64 vector for an empty device.
                    # No number may change during conversion to the wire type.
                    check((data.size == 0 and data.dtype == np.dtype("<f8")) or
                          (data.dtype.kind in "iu" and np.all(data >= 0)
                           and np.all(data <= np.iinfo(dtype).max)), "integer device data")
                else:
                    check(data.dtype == np.dtype("<f8"), "floating device data")
                check(data.ndim == 1, "rank")
                put(output, data.astype(dtype, copy=False))
        recorder.n_events = 0
        meter.n_events = 0
    check(nest.biological_time == 2000.0, "final simulated time")
    return dict(replies=count, spikes=spikes, vm=samples)


def python_host(spec, output):
    import ncp

    channel = ncp.spawn([sys.executable, "-s", str(HARNESS / "ncp2_owner7.py")], cwd=str(HARNESS))
    client = ncp.Client(channel, ncp.Contract.load(CONTRACT), timeout=600)
    count = 2000 // spec["delta_ms"]
    totals = {"spikes": 0, "vm": 0}
    try:
        client.open()
        opened = client.call("prepare", spec).body
        check(type(opened) is dict and opened == {"first": 1} and type(opened["first"]) is int,
              "first cell")
        for _ in range(count):
            body = client.call("step", {}).body
            check(type(body) is dict and set(body) == {k for k, _, _ in COLUMNS}, "keys")
            for name, kind, layout in COLUMNS:
                value = body[name]
                check(type(value) is ncp.Array and value.dtype == kind and len(value.shape) == 1,
                      "reply type")
                data = np.frombuffer(value.data, dtype=layout)
                check(data.shape == value.shape, "shape")
                put(output, data)
                if name == "senders":
                    totals["spikes"] += len(data)
                elif name == "vm_senders":
                    totals["vm"] += len(data)
        finished = client.call("finish", {}).body
        check(type(finished) is dict and finished == totals and all(type(v) is int for v in finished.values()),
              "owner totals")
        client.close()
    finally:
        channel.close()
    check(channel.process.wait(timeout=120) == 0, "owner exit")
    return dict(replies=count, **totals)


if __name__ == "__main__":
    arm, text, path = sys.argv[1:]
    check(arm in ("whole", "stepped", "python"), "unknown arm")
    settings = json.loads(text)
    with Path(path).open("xb") as file:
        result = python_host(settings, file) if arm == "python" else direct(settings, file, arm == "whole")
    print(json.dumps(result))
