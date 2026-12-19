# Model checks of NCP 2

Five programs check the reference SDKs against the exchange rules of [section 7](../spec/NCP-2.md), the [lockstep profile](../spec/NCP-2-LOCKSTEP.md), and the [rounds profile](../spec/NCP-2-ROUNDS.md).
They complement [the Lean proofs](../formal/README.md). Each test has a finite scope. See the [review of the earlier checks and their corrections](../docs/NCP-2-EVIDENCE.md).

| Program | What it checks | Against |
| --- | --- | --- |
| [`simulate.py`](simulate.py) | The Python client and owner together, in every reachable state of bounded runs with faults (5,150,954 states, 13/13 mutants) | The eight properties of section 7.7, and progress without faults |
| [`lockstep.py`](lockstep.py) | The Python owner with the lockstep profile and a stepping client, in every reachable state of bounded runs with faults (565,424 worlds in gate / 13.6M outside, 17/17 mutants) | Seven safety properties, a stable holder, and progress without faults |
| [`rounds.py`](rounds.py) | The Python owner with the rounds profile across multi-agent submissions, deadlines, exclusions, and failures (1,862 worlds, 3,603 transitions, 12/12 mutants) | Nine properties (R1–R9): roster order, record agreement, permanent exclusion, failure finality, barrier, and progress |
| [`rust_model_check.rs`](../rust/examples/rust_model_check.rs) | The compiled core reaches 5,507 states with up to two faults and 35,947 with up to three. | Core execution, ordering and client reports for four scripts. Lockstep and Rounds have separate tests. |
| [`conformance.py`](conformance.py) & [`../formal/test_oracle.py`](../formal/test_oracle.py) | The Python and Rust owners on 20,000 random traces (10/10 defects caught), plus focused Python & Rust client and transcript checks (24 notices, retries, declines, transcripts) | The compiled Lean 4 model oracle (`ncp2-oracle`) |

## simulate.py: an exhaustive check of the client and owner

The program drives the real state machines of the Python SDK: the client functions `request`, `receive`, `time_out`, and `closed`, and the owner function `step`.
They exchange real frames. The program only moves frames and checks results. It restates no protocol rule.

It explores two network models:

- **message** (Zenoh binding): frames can be lost, repeated, delayed, and reordered, and the client resends requests on timeout.
- **stream** (byte-stream binding): one ordered stream in each direction.

It explores every interleaving of client steps, owner steps, timeouts, and these faults up to a budget:

- Frame loss and duplication (`message`).
- Owner restart or session expiry, while copies of earlier-opening requests can still arrive (`message`).
- Owner stop.
- Faulty-client or second-writer requests: sequence gap, wrong acknowledgement, conflicting next sequence number, and post-end request (`message`).
- Broken connections and damaged frames (`stream`).
- Response replaced by a `bad_frame` or `shutdown` notice replayed from another connection under a shared key (`stream`).

The application declines `bad` bodies, fails on `fail`, and returns an oversize result on `big`.
On `busy` bodies, the search branches between declining with `conflict` (plus reason) and executing the request.
Five call scripts exercise `ok`, `declined` (`body_invalid`, `conflict`, `unknown_op`), `owner_failure`, `result_too_large`, `ncp.ping`, and `close`.

In every reachable state, the search checks properties 1 to 8 of section 7.7.
It also checks that a stopped owner admits nothing and that fault-free runs without timeouts produce the expected verdicts.
With two faults, it reaches 5,150,954 states (6 to 12 minutes on an Apple M4 Max depending on load). With one fault, it reaches about 207,000 states in a few seconds.

`--self-test` injects thirteen known defects into the SDK state machines one at a time and requires a violation for each.
Ten defects target core owner and client rules: missing acknowledgement check, accepted gaps, forgotten kept request, post-end execution, unkept decline, unkept `conflict` response (caught by property 5), constant nonce, ignored stop, response accepted for another request, and timeout reported as "not executed".
Three defects reproduce earlier specification rules: trusting `session_expired`, treating a rejected call as "not executed", and trusting an unbound nameless notice (as revision 3 allowed).

### What the check found

The first run found a gap in revision 2 of the specification.
The owner restarts, or the session expires. A delayed copy of the `open` request then opens the session again.
A later call acknowledges the response of the lost opening, so the owner rejects it with `ack_mismatch` or `seq_gap`.
Revision 2 told the client that a rejection meant "nothing ran", but an earlier copy of the call may have executed in the lost opening.
Rule 7.6.4 of revision 3 closes the gap: a rejection of a request other than `open` ends the session, and the request is possibly executed.

### Limits

- The runs are bounded: four calls, at most two faults, and one copy for each time limit.
- Only the Python client and owner run here. The Rust client applies the same rules, and the shared client vectors test it.
- The model has no clocks, and it has one session for each owner.

## lockstep.py: an exhaustive check of the lockstep profile

This program drives the real Python SDK (`ncp.owner.step` with `ncp.Lockstep`, revision 5) and `ncp.client` over real frames. A driver runs `open`, `take`, `step`, `step`. It acts on decline reasons: after `ncp.lockstep.holder` it retakes the ticks in the same session, and after `ncp.lockstep.term` it retries `take` with the reported term. After a possibly executed step, it opens a new session, takes the ticks, and computes the verdict with `ncp.lockstep.judge` (the function used by `LockstepClient.recover`).
After a recovery with no verdict, the client continues from the clock of the take, matching `LockstepClient.recover`.
The search covers two shapes: one owner per connection (byte stream) and one owner per session identifier (Zenoh), both with fresh and reused session identifiers.
Delay, reordering, and timeouts are unbounded. Injected faults cover frame duplication, frame loss, session expiry, restart keeping clock and history, restart keeping clock with a new history, restart to the same tick with another state, restart to any earlier saved clock with a new history, and a second client taking and stepping.

In every reachable world, the search checks:

- **S1.** A step with verdict "did not run" never runs before or after, even across restores to earlier clocks. "Ran" is always true.
- **S2.** A step runs only in the opening whose take ran last.
- **S3.** Ticks count steps in the owner's state once each.
- **S4.** The client must give a definite answer when the two clocks and uncertain request determine it. A separate observer also compares the actual earlier steps at takeover. The client cannot read the observer's list.
- **S5.** Accepting `open` changes neither the clock nor the holder.
- **S6.** After "did not run", the state at the take matched the state that the step answered.
- **S7.** Every profile decline names a true reason and true facts (holder, term, tick, state, or max limit). Permanently invalid bodies carry no reason.
- **L1.** No frame takes the ticks from the client's opening while the owner holds it, unless another client takes them.
- **Progress.** Fault-free runs without timeouts finish. The search checks progress in every world where only fault transitions remain.

With one fault, the search reaches 565,424 worlds (60 to 120 seconds on an Apple M4 Max), and every property holds.
With two faults the four searches total **13,621,815 states** and **36,362,645 transitions**.
The [four subtotals](../docs/NCP-2-EVIDENCE.md) reproduce on `9ae9aa6` and with the revised checks.
The program now prints the sum to avoid transcription errors.
To reproduce it use `python3 -IB model/lockstep.py --faults 2 --max-worlds 8000000`.
The limit applies to each of the four searches. Exceeding it is an incomplete run.
`--self-test` injects seventeen known defects (at least one per property) and catches all seventeen. Defects include session-ID holders (rev 2), takeover in `open` (rev 3), verdict without history (rev 4), restore keeping history, and wrong decline reasons. Because a holder step with a wrong tick is unreachable here, SDK tests verify `ncp.lockstep.tick` facts directly.
Two defects (ignoring or failing to advance term) break only L1: terms keep the holder stable, while verdicts do not rely on terms.

### Limits

- The runs are bounded: one stepping client with two steps, at most three sessions, and one fault in the gate. Runs outside the gate checked revision 4 with two faults on 15 November 2026, revision 5 on 18 November 2026, and revision 5 on the December 2026 optimized SDKs (`9ae9aa6`) on 15 December 2026.
- Each owner step is atomic in the search, so the wait of a take for a running step is outside it. The SDK tests check that wait in both languages.
- The check does not cover an application that fails in a step (profile, rule 5.5), `result_too_large`, a stopping owner, bad frames, readers (rule 3.5), or more than one stepping client: the other client is atomic and steps once.
- The program drives the session client of the SDK and its own stepping program, and shares only `judge` with `LockstepClient`. The checks of `LockstepClient` and `take` on the responses (profile, rules 3.4, 6.1, 6.2, and 6.3) have SDK tests in both languages instead.
- Only the Python SDK runs here. The Rust SDK has the same rules, and its tests replay the cases that the search found.

## conformance.py: the owners against the Lean model

The program sends the same random traces to three owners: the compiled Lean model (`--oracle`), the Python owner, and an external owner program (`--owner`).
The traces hold correct, repeated, stale, skipped, and foreign requests, every `open` verdict, invalid, failing, and too large calls, unknown operations, `ncp.ping`, `close`, exact copies of earlier requests, stops, and restarts of the owner.
For every input, all owners must give the same outcome and code.
A response that the owner sends again must have the same bytes.
The application of the Python owner and [`model_owner.rs`](../rust/examples/model_owner.rs) record what they execute, and no request may execute twice, also across restarts.
The run fails if the traces do not reach every code that an owner sends.

An external owner program speaks a command protocol on its standard input and output, so that the harness can stop and restart it:
`n` starts a new owner, `s` stops it, and `r` with a length and a frame asks for the response.
[`../rust/examples/model_owner.rs`](../rust/examples/model_owner.rs) drives the Rust owner in this way.

`--self-test` runs the Python owner with ten known defects, one at a time, and the traces must detect each.

## rounds.py and rust_model_check.rs

[`rounds.py`](rounds.py) explores the real Python `Rounds` implementation across bounded multi-agent worlds with concurrent submissions, deadlines, exclusions, and failures (1,862 reachable worlds, 3,603 transitions, properties R1–R9, 12/12 mutants caught).

[The Rust program](../rust/examples/rust_model_check.rs) applies loss, copies, replay, stops and restarts to four core scripts.
At fault budgets two and three it visits 5,507 and 35,947 core states through 15,473 and 136,434 transitions.
It checks each reply against the current path, including the actual timeout and close decisions.
Three selected changes in the search must trigger their own diagnostics.
A [separate test](test_rust_timeout.py) changes the SDK decision itself.

Rust also checks eight Lockstep conditions and runs eight Rounds scenarios.
Six thread launch plans exercise concurrent calls. They do not force six distinct arrival orders.
These examples cannot establish every property in the Python searches.

## Commands

From the repository root:

```text
python3 model/simulate.py --faults 2                 # the exhaustive Python core check
python3 model/simulate.py --faults 2 --self-test     # its mutation test (13/13)
python3 model/lockstep.py --faults 1                 # the Python lockstep profile check
python3 -IBS model/test_rust_timeout.py             # disposable Rust build
python3 model/lockstep.py --faults 1 --self-test     # its mutation test (17/17)
python3 model/rounds.py                              # the Python rounds profile check
python3 model/rounds.py --self-test                  # its mutation test (12/12)
cargo run --manifest-path rust/Cargo.toml --release --example rust_model_check -- 3
cargo run --manifest-path rust/Cargo.toml --release --example rust_model_check -- --self-test
python3 model/conformance.py --traces 20000 --oracle formal/.lake/build/bin/ncp2-oracle \
    --owner rust/target/release/examples/model_owner
python3 model/conformance.py --traces 20000 --self-test --oracle formal/.lake/build/bin/ncp2-oracle
python3 -I formal/test_oracle.py
```

[`../scripts/check_ncp2.sh`](../scripts/check_ncp2.sh) runs these gate commands automatically.
