# A Rust NCP owner that steps NEST

The [earlier Rust client](../step-replay/README.md) called a Python owner. Here a
[**Rust owner**](src/lib.rs) accepts requests, checks the next tick, calls
`nest.Simulate(1.0)` and reads the devices. Rust returns six typed arrays through the
Rust SDK. A [Python owner](worker.py) implements the same application. A Python client
calls each owner over a private pipe pair with frame digest checks on.

Both owners call **PyNEST in the owner process**. Python starts the interpreter, builds
the networks and runs the NEST exit hook. Rust calls the Python API through PyO3 0.30.1.
This is not a standalone Rust binding to a NEST C ABI. The [NEST project](https://github.com/nest/nest-simulator/tree/v3.11)
describes its Python interface. This harness is not an upstream NEST interface.
It adds no feature to the NCP wire format or dependency to either SDK.

## What matched on the two installations?

On 27 December 2026 we used the SDKs at
[`51de40f4`](https://github.com/sepahead/NCP/commit/51de40f4ba00d39da3d9f55898903bb7bde256dd)
with this new harness. The [manifest](records/manifest.json) identifies the harness
sources separately from that Git revision. The current build manifest follows the
candidate SDK. Use the pinned version and source hashes for a historical comparison.
The first 3.10 pilot failed during extension
import with `libpython` linked. We changed the extension linkage before the measured runs.
The setup seed was not a measurement seed.

On **each** NEST build below, both owners matched all 2,000 reads in 20 trials per owner.
The reference contained 20,394 spikes, including 12,754 offsets with bits different from
positive zero. It also contained 2,534,400 voltage samples and 434 reads with no spikes.
Count the same reference once, not once per owner. The table applies separately to both
builds. It gives means and sample standard deviations over five seeds per row.

| Model | Threads | Spikes per run | Quiet reads per run | Voltage samples per run |
| --- | ---: | ---: | ---: | ---: |
| `precise` | 1 | 1,273.4 ± 7.27 | 9.6 ± 0.89 | 126,720 ± 0 |
| `precise` | 2 | 1,277.4 ± 4.93 | 9.4 ± 0.89 | 126,720 ± 0 |
| `brunel_stdp` | 1 | 764.0 ± 2.35 | 34.0 ± 1.87 | 126,720 ± 0 |
| `brunel_stdp` | 2 | 764.0 ± 1.41 | 33.8 ± 1.79 | 126,720 ± 0 |

### Equal totals, different cells on the MUSIC link

With two threads at seed 20261285, both the recorder and the peer counted **764 spikes**.
Matching the channel, time and number of copies left 378 missing and 378 extra.
Before `Prepare`, the NEST connection query reported these one-based source cell IDs.
We joined the rows by receptor, not by the order of the query result.

| MUSIC receptor | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requested cell | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| Reported source | 2 | 2 | 4 | 4 | 6 | 6 | 8 | 8 |

In each of five two-thread runs the proxy delivered 64 of 128 intended trains intact.
The mean missing count was 378.8 (sample SD 1.10). The mean extra count was 378.6
(sample SD 2.30). With one thread all 128 trains matched in all five runs.
At both thread counts the pre-run query predicted all received trains. The ordinary
recorder query reported all 128 distinct sources. Direct MUSIC replay of the recorded
events preserved every train in all ten cases. Neither route used NCP.
The [secondary activity check](ACTIVITY.md) shows how one-millisecond bins can hide timing errors.

### Recount without NEST

Run these commands in this directory with Python 3.11 or later:

```sh
python3 -IBS retained.py
python3 -OIBS retained.py
```

The [owner records](records/owners.jsonl.xz) contain all four arms' spikes, grouped by
read. Each triple gives cell, grid step and the hexadecimal binary64 offset word.
The compact check compares all triples and read boundaries. It checks voltage counts
and digests, **not the original voltage values**. The full check below compares the
values and verifies the transcripts and execution logs before export. Their hashes
identify those larger files. Local hashes do not authenticate a record.

The [MUSIC records](records/music.jsonl.xz) include both connection tables, all local,
injected and received events, exit codes and comparisons. Replay checks the recorded
findings, including the five failed deliveries. A successful recount is not a successful
link test. The launch and readback commands below return a nonzero status for a mismatch.

## Which process can advance each network?

Give each independent kernel its own process. Keep all calls to one kernel on its main
thread. NEST can still use OpenMP workers internally. Set `local_num_threads` before
creating nodes. Check that value and `total_num_virtual_procs` in the running kernel.
Do not infer the number of workers from `OMP_NUM_THREADS`.

The [application contract](contract.json) names three operations:

1. `prepare` must name the opening nonce and the exact assigned configuration. Only
   this operation builds the network. Opening the session does not build it.
2. `step` must name this opening, model and next integer tick. The first tick is zero.
   The step returns the same identifiers, spike cells, steps and offsets, and voltage
   cells, steps and values. Each cell ID is local to its network. Both networks use
   IDs 1 to 128. Never join their results by cell ID alone.
3. `finish` requires all 100 ticks. No further step or prepare can succeed.

The client sends each tick to both processes before it waits for either response.
It checks both responses before starting the next tick. Results from different owners
are not one transaction. If a reply is lost, one kernel might already have advanced.
Do not start the same action in a new opening to recover an unknown result.
The test log distinguishes entry into the simulator from return and receipt. The log
is local diagnostic evidence, not a durable recovery protocol or an authenticated record.

## Run the paired checks

Read the [plan and failure rules](PROTOCOL.md) first. Use an empty output location for
each interpreter. Start in this directory. Use an existing Python environment with
NEST, NumPy and OpenMP. Do not install this extension into that environment.

| `NEST_VERSION` | Python | NumPy | MUSIC check |
| --- | --- | --- | --- |
| `3.10.0` | 3.11.15 | 1.26.4 | Requires MUSIC 1.2.1 and Open MPI 5.0.10 |
| `3.11.0` | 3.11.13 | 2.4.6 | Not part of this setting |

Set `PYTHON` to the absolute interpreter path. Set `NEST_VERSION` from the table.
The following commands use a POSIX shell. The build must use extension-module linkage.
Linking a second `libpython` can crash a statically linked interpreter on import.

```sh
work=$(mktemp -d)
export PYO3_PYTHON="$PYTHON" CARGO_TARGET_DIR="$work/target" CARGO_BUILD_JOBS=2
PYO3_BUILD_EXTENSION_MODULE=1 cargo build --locked
PYO3_BUILD_EXTENSION_MODULE=1 cargo clippy --all-targets --all-features --locked -- -D warnings
cargo fmt --check
# The Rust test executable needs the interpreter library, unlike the extension.
pylib=$("$PYTHON" -IB -c 'import sysconfig; print(sysconfig.get_config_var("LIBDIR"))')
DYLD_FALLBACK_LIBRARY_PATH="$pylib" cargo test --locked
lib="$CARGO_TARGET_DIR/debug/libnest_owner.so"
if [ "$(uname -s)" = Darwin ]; then lib="$CARGO_TARGET_DIR/debug/libnest_owner.dylib"; fi

"$PYTHON" -IB run.py pilot "$work/pilot" --lib "$lib" --nest-version "$NEST_VERSION"
"$PYTHON" -OIB run.py check-pilot "$work/pilot" --lib "$lib" --nest-version "$NEST_VERSION"
for mode in -IB -OIB; do
    "$PYTHON" "$mode" controls.py "$work/pilot" --lib "$lib" --nest-version "$NEST_VERSION"
done
"$PYTHON" -IB run.py run "$work/paired" --lib "$lib" --nest-version "$NEST_VERSION"
for mode in -IB -OIB; do
    "$PYTHON" "$mode" run.py check "$work/paired" --lib "$lib" --nest-version "$NEST_VERSION"
done
```

Keep the same binary, checkout and interpreter for readback. Keep `plan.json`, direct
captures, transcripts, receipts, execution logs and any failure records. A changed
source or binary needs a separate run. The [checker](checks.py) compares the actual
records, not just their digests. It compares a whole simulation with stepped NEST,
then compares each reply with the stepped reference. The final millisecond has not
reached the meter at the last read. Check all 990 available samples for each cell.
A quiet read still occupies a tick.

The [controls](controls.py) discard a completed response before the client accepts it.
The client must report an unknown outcome. The owner must have recorded one start and
one return. The missing close intentionally makes this control worker exit with an error.
The test also checks wrong-thread calls, repeated ownership, lost quiet reads, bad response
types and disagreement between a transcript and the execution log.

## Check the separate MUSIC link

Read the [source-map prediction](MUSIC-PROTOCOL.md). Use the 3.10.0 environment above
with MUSIC support in NEST. Use a new absolute path without spaces for `MUSIC_OUT`.
The commands below start local MPI processes. Neither job uses NCP.

```sh
"$PYTHON" -IB music_link.py pilot "$MUSIC_OUT-pilot"
"$PYTHON" -OIB music_link.py check-pilot "$MUSIC_OUT-pilot"
"$PYTHON" -IB music_link.py run "$MUSIC_OUT"
"$PYTHON" -IB music_link.py check "$MUSIC_OUT"
"$PYTHON" -OIB music_link.py check "$MUSIC_OUT"
```

Read each exit status. Zero means all assigned channels matched. Status 1 means a
completed comparison found a discrepancy. Status 2 means the check is incomplete or invalid.
Keep a mismatch even if the two totals agree. Inspect `connections.json` by receptor
number, not by row position. Compare each receiver train with three separate records:

- the train of the intended cell in that run's recorder,
- the train of the source that the pre-run connection query reports,
- a direct replay of the recorder through a Python MUSIC output port.

Agreement with the second record does not repair a mismatch with the first. The control
changes the producer. It cannot identify a defect in a specific C++ function or prove that
an untested build behaves the same way. Do not use these checks to rank link speeds.

## Save a repeat on another revision

Keep the old records. Use new capture directories and repeat the full checks first.
Set `NCP310` and `NCP311` to the two `paired` directories. Use the `MUSIC_OUT` directory
from the five-seed run. Choose a new path `OUTPUT` for the export.

```sh
"$PYTHON" -IB retained.py "$OUTPUT" --export "$NCP310" "$NCP311" "$MUSIC_OUT"
python3 -OIBS retained.py "$OUTPUT"
```

The export needs NumPy and the matching SDK and harness sources. It does not require
NEST to read existing results. Keep the full captures separately for voltage and
request-history checks. The hashes of the original plans are in `manifest.json`.
