"""Source rank of the separate two-rank MUSIC check. No NCP session."""

import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness"))


def simulate(case):
    import nest
    import networks

    threads = case["threads"]
    networks.configure(nest, threads, case["seed"])
    if (nest.__version__ != "3.10.0" or not nest.build_info["have_music"]
            or nest.local_num_threads != threads or nest.rng_seed != case["seed"]):
        raise RuntimeError("unexpected kernel configuration")
    cells, recorder = networks.build(nest, "brunel", case["cells"], 1.0)
    proxy = nest.Create("music_event_out_proxy", params={"port_name": "spikes_out"})
    for channel, cell in enumerate(cells):
        nest.Connect(cell, proxy, syn_spec={"music_channel": channel})
    ack = nest.Create("music_event_in_proxy", params={"port_name": "ack_in", "music_channel": 0})
    nest.Connect(ack, nest.Create("parrot_neuron"), syn_spec={"delay": 1.0})
    def connections(target):
        table = nest.GetConnections(target=target).get()
        return {k: table[k] for k in ("source", "receptor", "target", "target_thread")}

    with open("connections.json", "x") as out:
        json.dump(dict(proxy=connections(proxy), recorder=connections(recorder)), out)
    nest.Prepare()
    try:
        nest.Run(float(case["duration_ms"]))
        events = recorder.events
        with open("recorded.json", "x") as out:
            json.dump(dict(case=case, first=int(cells[0].global_id), proxy=int(proxy.global_id),
                           recorder=int(recorder.global_id),
                           senders=events["senders"].tolist(), times=events["times"].tolist()), out)
    finally:
        nest.Cleanup()


def replay(case):
    import music

    setup = music.Setup()
    dt = setup.config("timestep")
    out = setup.publishEventOutput("spikes_out")
    out.map(music.Index.GLOBAL, base=0, size=case["cells"])
    ack = setup.publishEventInput("ack_in")
    ack.map(lambda *_: None, music.Index.GLOBAL, base=0, size=1, accLatency=2 * dt)
    data = json.loads(Path("recorded.json").read_text())
    schedule = sorted((time / 1000, sender - data["first"])
                      for time, sender in zip(data["times"], data["senders"], strict=True))
    sent = []
    runtime = music.Runtime(setup, dt)
    for index, _ in enumerate(runtime):
        if index >= case["duration_ms"]:
            break
        while len(sent) < len(schedule):
            time, channel = schedule[len(sent)]
            if round(time * 10000) > 10 * (index + 1):
                break
            out.insertEvent(time, channel, music.Index.GLOBAL)
            sent.append([channel, time])
    runtime.finalize()
    with open("sent.json", "x") as out:
        json.dump(sent, out)


if __name__ == "__main__":
    spec = json.loads(os.environ["MUSIC_CASE"])
    {"proxy": simulate, "replay": replay}[os.environ["MUSIC_ARM"]](spec)
