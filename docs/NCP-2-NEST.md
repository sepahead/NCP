# What should a NEST owner send to a robot?

Start with the decision the receiver must make. A count can drive a controller. It cannot tell a learning rule when a particular neuron fired. A cell that emits no spike can still respond to an electrical connection.

| Decision | Return from the owner | Do not infer |
| --- | --- | --- |
| Set an axis from a population rate | Count, population identity and complete time window | Individual spike times or the state of an unread interval |
| Act on the order of spikes | Cell, integer step, offset, grid spacing and first reply for every occurrence | Order from a count, a rounded timestamp or arrival order on the wire |
| Observe two electrically coupled cells | Voltage samples and spikes from the same kernel | Electrical coupling from two separate spike feeds |
| Advance several simulated bodies | One checked observation per source and one combined request per world | One independent step for each connection |

The application selects the model and defines the units. The NCP 2 SDKs exchange typed data. They do not supply a neuron model, a gap-junction solver or a safe physical controller.

## Choose the owners before the threads

<a href="diagrams/ncp2-layouts-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-layouts-dark.svg">
  <img src="diagrams/ncp2-layouts-light.svg" width="100%" alt="One or two NEST kernels feed one or two simulated worlds. Share each read, combine all required inputs in plan order and step each world once.">
</picture>
</a>

A **kernel** holds one mutable NEST simulation. It can contain many networks and populations. A **world** can hold several robots, each with several parts. Count independent states, not neurons, ports, agents, subscribers or motors.

1. Give each independent kernel its own process. Use only its main thread to call PyNEST.
2. Before creating nodes, set `local_num_threads`. Read it back with `total_num_virtual_procs`, `rng_seed` and `resolution`. On one rank, the number of virtual processes must match the thread count. An `OMP_NUM_THREADS` setting is not a measurement.
3. Use scheduler workers for independent calls. Do not let two workers advance the same kernel or world.
4. Read each required kernel once per tick. Reuse its response identity on all outgoing routes.
5. Check the source, unit, tick, response identity and complete observation interval. Wait for all required contributions. Combine them in plan order, not in completion order.
6. Give each world one request for its current state. Wait for the required replies before the next tick.

**A missing reply is not a negative result.** Stop further dispatch if a required outcome is unknown. Another owner in the same group can already have advanced. A new opening cannot undo an advance or recover the old owner's retained response.

The [Engram and CREBAIN check](../benchmarks/application-loop/RESULTS.md) used two scheduler workers and **one** thread inside each kernel. The four layouts matched their own serial runs on each NEST build. Hiding a successful reply after recording stopped all four loss runs. These checks did not measure the speed of multiple threads inside NEST.

For a rate controller, use the complete interval. In that application the first 20 ms step gives counts for `(0, 19 ms]`.
The next gives `(19, 39 ms]`. The first interval is shorter. Use its actual duration when converting a count to a rate.

### When is the last spike available?

The [standalone Engram service](design/NCP-2-MIGRATION.md#revision-8-adoption) reports execution time and the end of the complete interval separately.
A later local check used four native threads and 1,024 steps of 1 ms on each newer build.
Direct NEST recorded 270 spikes. The service reported **269 in complete intervals and one pending** at exactly 1,024 ms.
The last complete interval ended at 1,023 ms. Do not add that last spike to an earlier window or replace the unread interval with zero.

Reusing the same observation for two worlds must not trigger another neural step.
When a reply is missing or has the wrong clock, stop the affected loop. A fresh service starts from its own initial state.
These are separate checks of the count service. They do not show a speedup from combining scheduler workers with native threads.

## Preserve a spike between grid points

NEST's [`iaf_psc_exp_ps`](https://nest-simulator.readthedocs.io/en/v3.11/models/iaf_psc_exp_ps.html) can emit a spike inside a grid interval. Set `time_in_steps=True` on the [spike recorder](https://nest-simulator.readthedocs.io/en/v3.11/models/spike_recorder.html). Keep the integer step `s`, the grid spacing `h` in milliseconds and the binary64 offset `o` in milliseconds. NEST [subtracts the offset](https://github.com/nest/nest-simulator/blob/v3.11/testsuite/pytests/stimulating/test_spike_poisson_ps_base2.py#L29-L41):

```text
event time in ms = s × h − o
                 = 86 × 0.1 − 0.03619341370071405
                 ≈ 8.5638065863
```

<a href="diagrams/ncp2-spike-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-spike-dark.svg">
  <img src="diagrams/ncp2-spike-light.svg" width="100%" alt="Cell 1 fired about 0.0362 ms before 8.6 ms. Replies 1 through 8 had no spikes. The event first appeared in reply 9. Rounding to a grid step loses the offset.">
</picture>
</a>

This is a recorded event, not an illustration made by rounding the input. It comes from NEST 3.10.0, seed 20261271, one thread, cell 1. The first eight spike reads were empty. The ninth contained six spikes. The offset word was `3fa287f17059af40`. Keep the original word for comparisons. Use the decimal time for display only.

The [example application](../benchmarks/nest-campaign/rust-owner/worker.py) returns these six one-dimensional arrays. Corresponding entries form rows. The three columns for one device must have equal lengths. The two devices can return different numbers of rows.

| Device | Cell (`u32`) | Grid step (`i64`) | Value (`f64`) |
| --- | --- | --- | --- |
| Spike recorder | `senders` | `steps` | `offsets` in ms |
| Multimeter | `vm_senders` | `vm_steps` | `vm_values` in mV |

Keep the kernel identity with each local cell ID. Cell 1 in kernel A is not cell 1 in kernel B. Keep the opening, tick and request identity with the response. Count repeated events separately. An empty spike read is still a response. Distinguish model time from the reply that first made the observation available and from wall-clock time.

In the [RC8 check](../benchmarks/nest-campaign/gap-owner/README.md), each owner matched all 2,000 stepped reads on each build. All 12,754 offsets from the precise model were strictly between 0 and 0.1 ms on each build. The other 7,640 spikes came from a network with plastic synapses and grid times. The Rust owner calls **PyNEST through PyO3** in its own process. It is not a separate Rust implementation of the NEST solver.

The tested Engram and CREBAIN controllers use `iaf_psc_alpha` and counts. Their count contracts do not export these precise events. To use the event columns in a controller, agree on a distinct application contract. Reject a counts-only peer before a step. An NCP 2 version match alone is not sufficient.

## Keep a gap junction inside the solver

A gap junction couples the cells through their membrane voltages. Current into one cell depends on the difference between the two voltages. A list of spikes does not describe that difference.

Use a model that supports electrical coupling, such as [`hh_psc_alpha_gap`](https://nest-simulator.readthedocs.io/en/v3.11/models/hh_psc_alpha_gap.html). Create both directions of the [gap junction](https://nest-simulator.readthedocs.io/en/v3.11/models/gap_junction.html) with the same parameters. Do not give it a chemical synapse delay. For example, inside the kernel owner:

```python
cells = nest.Create("hh_psc_alpha_gap", 2)
cells[0].I_e = 230.0  # pA
cells[1].I_e = 0.0
nest.Connect(
    cells[0], cells[1],
    {"rule": "one_to_one", "make_symmetric": True},
    {"synapse_model": "gap_junction", "weight": 0.5},
)
```

See the [complete builder](../benchmarks/nest-campaign/gap-owner/study.py) for the kernel settings, reciprocal edge check and recording devices. NEST uses waveform relaxation to exchange voltage information during integration. One owner requests the advance. NEST can place the cells on different workers inside that simulation.

<a href="figures/ncp2/ncp2-gap-voltage-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/ncp2/ncp2-gap-voltage-dark.svg">
  <img src="figures/ncp2/ncp2-gap-voltage-light.svg" width="100%" alt="In a held-out 230 pA test, the first cell emitted six spikes with or without the gap junction. Their times shifted. The second cell did not spike but its voltage changed by as much as 1.606 mV.">
</picture>
</a>

**What a count missed.** This example used NEST 3.11.0 with two threads and a 230 pA input to cell 1. Its last spike moved from 92.3 to 95.8 ms. Cell 2 never spiked. At 96.5 ms its voltage was about −69.604 mV without the connection and −67.998 mV with it. The 100 ms run provided voltage samples only through 99 ms. The graph stops there.

The [registered G1 test](../benchmarks/nest-campaign/gap-owner/PROTOCOL.md) compared the complete reads and the voltage change, not just spike totals. The unchanged totals are a follow-up observation. They do not imply that a controller using shorter windows would always return the same action.

**Do not split this junction between two independent NCP owners.** Exchanging the last voltage once per tick makes one side use an older sample. That is a different numerical model. A distributed solver would need a defined exchange of waveforms, a convergence rule and a way to reject or repeat a provisional interval. Retrying an NCP request does not rerun the numerical iteration. A checkpoint of the protocol alone cannot restore a simulator.

## Can another protocol carry the same observation?

Yes. Data representation, numerical coupling and recovery after a missing reply are three different questions.

| Route | What it can represent | What to check before comparing |
| --- | --- | --- |
| [MUSIC event output](https://nest-simulator.readthedocs.io/en/v3.10/models/music_event_out_proxy.html) | Timed events on named channels in a coupled simulation | Check the cell-to-channel map, timestamp conversion, multiplicity and availability at the receiving tick. |
| gRPC with [Protocol Buffers](https://protobuf.dev/programming-guides/encoding/) | A schema with cell IDs, signed steps, and `double` or explicit 64-bit words | Specify the units and batch boundary. Check what a repeat does after a lost response. |
| [ZeroMQ](https://libzmq.readthedocs.io/en/latest/zmq_send.html) | Messages containing a defined binary layout | Define lengths, byte order, identity and acknowledgment. Local send success does not establish a simulator advance. |
| [ROS 2 messages](https://design.ros2.org/articles/legacy_interface_definition.html) | Typed sequences in an application message or service | Specify model time, not just the publication timestamp. Define stale data and duplicate-step behavior. |
| [FMI co-simulation](https://fmi-standard.org/docs/3.0.2/) | A model interface with communication points and optional state capabilities | Check what the model exposes and what the coupling algorithm can iterate or restore. A sample is not a waveform. |

The table describes capabilities, not a speed ranking. In one [separate MUSIC run](../benchmarks/nest-campaign/rust-owner/README.md#equal-totals-different-cells-on-the-music-link), both sides counted 764 spikes. Matching channel, grid time and multiplicity found 378 missing and 378 extra. The source map already showed repeated cells. Direct MUSIC replay preserved all trains in that check. It was not a precise-neuron or gap-junction test.

For a fair comparison, give each route the same model, thread count, payload, validation and recovery obligations. Check every observation against its own direct reference before comparing latency. See the [comparison limits](design/NCP-2-COMPARISON.md#check-the-data-before-comparing-two-couplings) and the [ownership map](NCP-2-MODULES.md).
