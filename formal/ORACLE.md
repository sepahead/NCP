# NCP 2 model oracle

Build with `lake build --wfail` in `formal/`. Run `.lake/build/bin/ncp2-oracle`.
Send one space-separated command per line. Each nonempty input produces one flushed line.
A syntax error or a detected identity collision stops the process with an error.
[Oracle.lean](Oracle.lean) retains the original owner grammar and output.

`reset` clears the owner, client and identity cache. `restart` clears only the owner.
`stop` stops the owner. Each returns `-`. Client and transcript commands do not drive the owner.
Start a new independent trace with `reset` to bound the identity cache.

## Client commands

```text
creset LOSSY RETRIES [SESSION]
csend OP BODY
crecv SESSION SEQ REQUEST OUTCOME CODE VALUE
cnameless CODE SESSION KEPT
cinvalid
ctimeout
cclosed
```

- `creset` returns `-`. LOSSY is 0 for byte streams or 1 for lossy delivery. RETRIES counts extra copies. SESSION defaults to 1.
- `csend` uses OP `open`, `step`, `unknown`, `ping` or `close`. BODY is an abstract natural number, including for open.
- `crecv` supplies an already decoded protocol-2 response. REQUEST is its decimal request token. Use `=` to name the pending request.
- OUTCOME is `ok`, `declined`, `rejected` or `ended`. CODE is `-` for no code or the wire spelling of a decoded owner code from §7.5.
- VALUE is one token from the table below. The oracle accepts combinations that an owner would never send.
- `cnameless` supplies an ending with null names. CODE is `bad_frame`, `shutdown` or `other`. The two body fields independently accept a number or `-` for absent.
- `cinvalid` supplies a failed decode or mismatched named protocol version. `ctimeout` applies one time limit. `cclosed` ends the binding.
- All numeric inputs use unsigned decimal notation. The model has no machine integer overflow.

| VALUE | Projection |
| --- | --- |
| `opened:B:N` | Successful opening shape with bound B and nonce N. Project failed SDK opening validation to a different shape. |
| `empty` | Empty body or a malformed opening response without the opening shape. |
| `detail` | Abstract decline or diagnostic body. This can represent an empty decline object. |
| `result:V` | Application value V. |
| `large:S:B` | Result size S and session bound B. |
| `json:S:L` | JSON size S and JSON limit L. The scan requires L = 1048576. |

Every client command except `creset` prints the following fields.

```text
ACTION SEQ ACK OPENED ENDED PENDING_SEQ PENDING_ID SENDS
```

ACTION is `send`, `resend`, `ran`, `notRun`, `rejected`, `unknown` or `idle`.
`idle` means no send or verdict. It includes ignored frames, blocked sends and closure without a pending request.
SEQ and ACK describe the last advance. ACK is `-` before the first advance.
OPENED and ENDED are 0 or 1. The final three fields are `- - -` without a pending request.
SENDS starts at 1. Each retry increments it without changing PENDING_ID.
Use ACK from the last advance as KEPT for a matching nameless response.

## Transcript command

```text
tscan [PROTOCOL SESSION SEQ OP ACK BODY RESPONSE_SESSION RESPONSE_SEQ REQUEST OUTCOME CODE VALUE]...
```

Each call runs `scan` from fresh on the whole line. Each group has exactly 12 tokens.
ACK accepts `-`, a decimal token, or `=` for the preceding response identity (none at the first exchange).
REQUEST accepts a decimal token or `=` for the request of this pair. The other fields follow the client grammar.
The output is `fresh` for zero pairs, `invalid` for a failed scan, or `last BOUND RESPONSE_ID` for an accepted nonempty prefix.
An invalid prefix cannot recover in the same scan.

## Operational commands

[SafetyOracle.lean](SafetyOracle.lean) adapts the [operational models](COVERAGE.md) to bounded test inputs.
Each `x` command starts its own example. None changes the core owner or client.
The commands use natural numbers. Boolean inputs are `0` or `1`.

| Command example | Interpretation |
| --- | --- |
| `cnotice 3 1 42` | Version, session and kept identity of a nameless shutdown. This command uses the current client. A version other than 2 gives an invalid event. |
| `x worker offer pass offer stop invalid offer` | Offer the same decoded call at different phases. Validation accepts `pass`, `decline` or `fault`. Finish with `ok`, `large`, `error` or `invalid`. Use `abandon` for a lost opening. The output shows entry, busy, other, silence (`-`) or verdict and code. |
| `x recovery 0 1 0` | Select the checkpoint after the call instead of before it, fail the callback, retain history. Output: checkpoint availability during validation and execution, monitor tick, final tick and recovery verdict. A stale checkpoint with retention is a deliberate counterexample. |
| `x rounds 2:7 3:11 1:29` | Submit member and byte pairs for roster 1, 2, 3. Each packet also has an empty attachment. Output: member, bytes and attachment count in callback order, or `waiting`. |
| `x receipts` | Project one bounded receipt journal with a one-batch window. The output fields are listed below. |
| `x book open:1 open:2 close:1` | Decode an owner schedule for one session identifier. Each number selects an opening. Use `pending:N` for an unanswered copy of the opening request. Output: consistency and completeness. |
| `x lease 300 1 301 1000300` | Issue time in ns, duration in ms, validation and invocation times in ns. Output: `decline`, `unknown` or `callback`. |
| `x queue 2 10 submit:6 dispatch submit:5 cancel:1 terminal` | Ticket and byte limits, then actions. `submit:N` charges N bytes. `cancel:N` targets ticket N. Also accepts `seal` and `release`. Output after each action: outstanding count and bytes. |
| `x route 0 65536 - 0:1:1:65536:0:- 5:1:1:65536:2:-` | Same host, bound, credential label (`-` for absent), then offers. Each offer gives transport, offered, available, capacity, protection and label. Output: zero-based index or `-`. |
| `x waves 2 1,2 3 4,5` | Failed registration number, then waves in order. Use 0 for no failure with positive registration numbers. Output: next tick (0 if fenced) and dispatched registrations. |

Transport numbers 0 through 5 mean iceoryx2, pipe, Unix socket, loopback TCP, TLS TCP and Zenoh.
Protection numbers 0 through 2 mean private local, mutual TLS and mutual TLS with access control.
Selection does not contact a peer. The transport comparison uses the Python selector without loading a transport library.

The [Rust ledger adapter](ledger_probe.rs) and Python verifier read the same ten generated owner recordings.
The test reads the SDK library path and its dependency directories from the same locked Cargo build.
It passes the exact SDK path to `rustc`. The libraries need not share a directory.
Run Cargo and `rustc` with the same toolchain. These fixtures are separate from the conformance vector roster.
They cover nonce-bearing opens, kept copies, interleaved closes and unanswered arrivals. They omit version 1 compatibility and nonadmission responses.

### Application receipt trace

`x receipts` prints nine values in order:

```text
before during after wrong_id after_next after_failure held_after_failure restarted retained
```

The test uses one member and three rounds under the [separate application contract](COVERAGE.md#optional-application-receipts).
It queries an absent key, then the original frame identity while the first callback waits.
The original session loses the reply. A new opening looks up the first result and checks the returned array.
A wrong identity does not match. A second success evicts the first batch.
The third callback fails. The test looks up both the failed third request and the retained second request.
After restart the old ticket cannot identify a receipt. The last field reports retention of the first result before eviction.

The driver builds `round_receipts` with Cargo and runs `python/tests/test_round_receipts.py --projection` with that binary.
Both directions use loopback with a server-assigned port. The peer mapping is a fixture, not an authentication test.
Lean projects a fitting result to one byte. The SDKs check the actual larger typed result, not that projection.

## Differential testing

```text
reset
creset 1 2
csend open 0
ctimeout
crecv 1 0 = ok - opened:65536:9
csend step 8
crecv 1 1 = declined conflict detail
tscan 2 1 0 open - 0 1 0 = ok - opened:65536:9 2 1 1 step = 8 1 1 = declined conflict detail
```

The two sends of open must have the same pending identity. The last client ACK must equal the final scan identity.
For the stream case, use `creset 0 2`, omit the timeout and replace the decline with `cnameless shutdown 1 K`.
Substitute the ACK from open for K. The expected action is `notRun`. A different K gives `unknown`. Lossy delivery ignores either notice.

Use a separate mapping between abstract tokens and exact SDK frame digests for each trace.
Compare equality and replay relationships. Lean uses `hash` on symbolic frames. Its numbers are unrelated to SHA-256 values.
Preserve the SDK request bytes across retries. A blocked send corresponds to SDK usage rejection, with no wire output.
Use distinct body labels for distinct application data. The projection loses metadata such as detailed decline reasons.
Do not collapse distinct wire responses when testing identity checks.

For transcript comparisons, supply one opening with ordered pairs and no transport records.
Compare common checks such as the predecessor acknowledgement and response names.
The SDKs also check directions, record integrity, time, unanswered requests, replays and multiple openings.
Conversely, the Lean scan checks admitted operation and body combinations that a file verifier need not reject.
A difference outside the common checks needs classification before it counts as a defect.

Run `python3 -I test_oracle.py` for focused comparisons with both SDKs.
The test builds the locked local Rust example [oracle_probe.rs](../rust/examples/oracle_probe.rs) via Cargo and compares its client and transcript transitions with `ncp2-oracle`.
Each SDK sees 24 notice cases, timeouts with and without retries, a named decline and two transcript cases.
The transcript cases use a valid pair of exchanges and a second run with a wrong acknowledgement.
The repository's 20,000-trace harness still drives only owners.
