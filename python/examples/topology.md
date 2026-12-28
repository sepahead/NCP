# One writer per simulator

The [Python](../ncp/topology.py) and [Rust](../../rust/src/topology.rs) schedulers are optional SDK modules for simulations.
They add no wire rule, feature negotiation, distributed transaction, or actuator authority.
Use a direct call if you already own all the state and need no scheduling boundary.

## Run the local examples

Run these commands from the repository root. They need no external simulator.

```sh
PYTHONPATH=python python3 -B python/examples/topology.py
cargo run --locked --manifest-path rust/Cargo.toml --example topology
python3 -I python/tests/test_topology.py
python3 -O -I python/tests/test_topology.py
cargo test --locked --manifest-path rust/Cargo.toml --test topology
```

The [Python example](topology.py) and [Rust example](../../rust/examples/topology.rs) use two kernels and two worlds.
Both programs print the same four local result identities at each of ten ticks. These are not NCP frame identities.

At tick `t`, kernels `k0` and `k1` give counts `t` and `t+1` for one retinal neuron.
Their motor populations give `2t` and `2(t+1)`.
The east world receives the two retinal counts in reverse kernel order for one grip.
The west world gets three inputs for its wrist and elbow.
Each reducer multiplies a count by its position, starting at one, and adds the products.
The expected results are `3t+1` and `9t+7`. Changing arrival order must not change either result.

## Choose owners, routes and time windows

1. Register each independent neural kernel once. Include all networks that share that kernel.
2. Register each independent world once. Include all bodies and parts that share its state.
3. Assign unique owner names. Use [operation-name syntax](../../spec/NCP-2.md#6-messages) for all names except the run identifier.
4. Supply ordered routes. Each selects a kernel, network, population, optional neuron, world and destination part.
5. Give each owner at least one route. Do not repeat an identical route.
6. Choose a fresh run identifier of 1 to 256 UTF-8 bytes. Save the plan and worker count with the run.
7. Set `tick_us` to a positive integer. Call `step(1)` first, then supply consecutive ticks.

One kernel can supply many destinations. A world can combine many inputs to one part, or update several parts together.
The scheduler filters the route list for that world and keeps the declared order.
Each contribution includes its source stamp, response identity and count. The application chooses the reduction and units.

The target simulation time is `tick * tick_us` microseconds. It cannot exceed `2^53 - 1`.
A kernel can declare a fixed `lag_us` from zero to `tick_us - 1`.
Its completed observation interval is `(max(0, end_us - tick_us), end_us]`, where `end_us = tick * tick_us - lag_us`.
A pending count is not zero. If the interval is not complete, do not publish a receipt.

An adapter checks the response against the actual session, request, state, channel roster and time window.
For an NCP call, keep the response frame identity. For a local result, use an application identity of 64 lowercase hexadecimal digits.
A kernel returns one unsigned 32-bit count per routed port. A world returns no counts.
Neuron indices also use unsigned 32-bit integers. In Rust, reject duplicate channels before collecting them into a map.
The scheduler checks the stamp and structure. It cannot establish that an adapter reported the truth.

## Scheduling and partial results

Each phase runs consecutive groups of up to `workers` owners in registration order, with 1 to 64 workers.
A group is a wave. The scheduler waits for every callback in that wave before starting another.
It issues no world operation until **all** kernel results pass. One owner gets at most one call per tick, regardless of route count.
The next tick requires a complete report. Expose feedback to the next tick only then.

| Result | Meaning |
| --- | --- |
| `Receipt` | The adapter returned a result that passed the local checks. |
| `NOT_STARTED` | The adapter has evidence that the operation did not start. |
| `STARTED_WITHOUT_OUTPUT` | The operation started but its output is unavailable. |
| `UNKNOWN` | A start is possible. Python exceptions and unwinding Rust callback panics can give this result. |
| `INVALID` | The response failed local checks. It does not establish non-execution. |
| `None` | This scheduler skipped the owner. |

Rust uses `Option<Result<Receipt, Failure>>` and Rust variant names for the same cases.
For one failed NCP call, use `Failure.from_execution(error.executed)` or Rust `Failure::from(error.executed())`.
Do this only if that call is the only operation that can advance the owner. Record its request identity separately.
Keep the [exchange assumptions](../../spec/NCP-2.md#77-properties) and the binding's retry rules.

Any failed wave stops further dispatch and permanently fences this scheduler. Peers in the same wave may already have advanced.
Keep the report for diagnosis. Never treat partial data as a complete observation or retry an unknown operation in another opening.
A process failure or interruption can prevent a report. Reconcile every possible start before recovery.
A new run name does not recover old state. A monitor read is not a serialized checkpoint.

The caller owns all external sessions and prevents other writers, including hidden aliases and other schedulers.
Use a context manager in Python and drop the Rust scheduler to join the workers.
Python workers can change between ticks. Put a thread-bound kernel behind its own service.
Bound waits inside adapters. A stalled callback can block its wave and shutdown.
Do not wait for another callback in the graph. No scheduler timeout can prove that a remote operation stopped.

## Optional Engram and CREBAIN lab

[The lab](topology_lab.py) uses the Engram `engram_ncp2_nest.service` process and the Rust `crebain-ncp-simulation` process.
It does not use Engram's backend or `neural_session` launcher. Each child gets a temporary home for MPI initialization.
The lab uses a local `lab.reducer` contract, not the standard `crebain.controller` contract or the CREBAIN manifest verifier.
It tests a synthetic policy, not a scientific model, a hardware deployment or timing.

For a recorded run use the [application check](../../benchmarks/application-loop/README.md). It retains the recordings and checks the opening contracts, SDK identities and cross-session links. For a shorter demonstration use the same input revisions in trusted fresh checkouts. Supply the absolute roots in `ENGRAM_COPY`, `CREBAIN_COPY` and `SDK`. Use a Python interpreter with PyNEST 3.10.0 in `NEST_PYTHON`.

The revision 7 development example used a Cargo path override in a copy. That does **not** test what an application builds from its own lockfile. For revision 8, use Rust 1.91.1, the unchanged application lockfile, a fresh target directory and an existing Cargo cache. Run from this NCP repository. The example does not install or fetch the input applications.

```sh
set -eu
sha=52716db0f7448b1caf7ddc1bb9ddd788d34f69a0
crate="$CREBAIN_COPY/src-tauri/crates/ncp-simulation"
manifest="$crate/Cargo.toml"
export CARGO_TARGET_DIR="$(mktemp -d)" RUSTUP_TOOLCHAIN=1.91.1
python3 -IBS scripts/check_ncp2_consumers.py --commit "$sha" rust "$manifest"
python3 -IBS scripts/check_ncp2_consumers.py --commit "$sha" python "$ENGRAM_COPY/packages/ncp2-nest/pyproject.toml" --checkout "$SDK"
cargo build --offline --locked --manifest-path "$manifest" --bin crebain-ncp-simulation
```

Run each shape with one drone per world. A nonzero exit is a failed check.

```sh
export PYTHONPATH="$SDK/python:$ENGRAM_COPY/packages/ncp2-nest/src"
lab() {
  "$NEST_PYTHON" -P -s -B python/examples/topology_lab.py --crate "$crate" \
    --body "$CARGO_TARGET_DIR/debug/crebain-ncp-simulation" "$@"
}
lab --kernels 1 --worlds 1
lab --kernels 1 --worlds 2
lab --kernels 2 --worlds 1
lab --kernels 2 --worlds 2 --drop
```

For NEST 3.11.0, use an Engram package that explicitly supports application contract `1.1.0`.
Select the matching interpreter and source copy. Run `lab --engram-contract 1.1.0 --drop` with the new `PYTHONPATH`.
The default remains contract `1.0.0`. The lab does not retry with another version.
Each version has its own serial reference. This comparison does not establish agreement across NEST versions.

The host reads the previous observations before advancing the kernels. It routes two populations to the `alpha.x` and `alpha.y` acceleration channels.
One local reducer per world sends one proposal for the drone. Each body checks the next tick and prior state digest.
The host uses at most two scheduler workers and one separate service thread per reducer.
The default eight steps advance 160 ms. Only the first 159 ms of neural observations are complete.
The lab checks the final unread interval without running a hidden step.

The serial reference visits all sources directly. A fresh scheduled run must match every decoded neural observation, action, world state and terminal result.
The lab checks temporary transcripts, including the links from named source replies through each ordered reduction to its world request.
The runs share adapters and simulators. Agreement does not establish independent interoperability or consumer migration.

`--drop` adds a fresh run that hides the second world's tick 2 reply **after recording it**.
The recording shows two successful world replies. The host has a receipt for `w0` and an unknown outcome for `w1`.
The check requires the same request identity at the loss and at the client. The scheduler must refuse both tick 2 and tick 3.
The incomplete run sends no `finish` operation. No physical device participates.
