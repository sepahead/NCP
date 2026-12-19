# Fault campaign

**Reading the revision 7 results.** Protocols 10 to 12 have 9,690 trials. Of these, 360 tested the owner after a client died. Of 9,330 step schedules, 841 have no step report. The logs show 3,611 starts for 4,296 uncertain steps and no contradictory verdict in the recorded cases. Nine separate long runs have 6.6 million calls.
The frozen protocols 8 and 10 refer to E1 to E9. The socket design inherited E1 to E8 from protocol 4.
It has no soak and provides no E9 result. E9 is tested separately in protocol 12.
The [new review](../../docs/NCP-2-EVIDENCE.md) records the deviation, replay and negative tests.

This directory holds twelve protocols and a bounded soak.
Protocol 1 tests NCP 1.0.1.
[Protocols 2 to 12](#protocol-2-ncp-2) test NCP 2 across pipes, Unix domain sockets, TCP, and the Zenoh binding, with Python and Rust clients and owners.
[Protocol 6](#protocol-6-protocol-5-with-revision-7-of-the-sdks) runs protocol 5 again with revision 7 of the SDKs, and [protocol 7](#protocol-7-revision-7-over-the-zenoh-binding) runs revision 7 over Zenoh.
[Protocols 8 and 9](#protocols-8-and-9-protocols-6-and-7-with-the-speed-changes-of-the-sdks) repeat protocols 6 and 7 after the November speed changes.
[Protocols 10, 11, and 12](#protocols-10-and-11-december-2026-hardened-and-optimized-sdks) repeat sockets/TCP, Zenoh, and pipes plus nine bounded soaks on the December 2026 hardened and optimized SDKs.
Protocol 1, from here on, is a campaign of 22 October 2026 that drives local NCP 1.0.1 sessions into the failures that the profile names.
It asks two questions: what happens in each failure, and does any failure make a client accept a wrong result.
All trials use SDK 1.0.1 with `LocalClient` and a Python or Rust owner on one computer.

[`PROTOCOL.md`](PROTOCOL.md) fixed the trials, design, outcome classes, and hypotheses before the recorded trials (SHA-256 in [`PROTOCOL.sha256`](PROTOCOL.sha256)).
On 24 October 2026, after the trials, the description of `kill-client` was updated to match the repository wording rules: it now names the trial process, which kills the client.
The text fixed before the trials, whose digest `PROTOCOL.sha256` and the schedule record, is in commit `bbe1d42`.
The updated file has the SHA-256 `c16fc877707f7671f929633ef5ea96c9dfda352982ddd401da91d7511388d863`.
[`PROTOCOL-SOAK.md`](PROTOCOL-SOAK.md) fixed a follow-up for memory growth before its runs.

## Computer, software, and times

The computer is the Apple MacBook Pro (Mac16,5, M4 Max, 128 GB, macOS 26.5.1) of the other benchmark records.
It was in normal use: other programs, a complete repository gate, and a mesh-generation job ran at the same time.
The 3816 trials ran on 22 October 2026 from 20:57:26 to 21:18:02 UTC, at the NCP commit `72967c9` with the harness of this directory.
[`results/trials.jsonl`](results/trials.jsonl) holds every trial, and [`results/analysis.json`](results/analysis.json) the classification.

## How a fault is injected

- [`harness/relay.py`](harness/relay.py) sits between the client and the owner and forwards length-prefixed frames.
  It flips one random bit of one random frame, including the four-byte length prefix, or forwards a random proper prefix of the frame and closes that direction.
- [`harness/fault_owner.py`](harness/fault_owner.py) is a Python echo owner that can stall, return a result larger than the frame, raise inside the backend, and record that it retired.
- [`harness/fault_client.py`](harness/fault_client.py) runs one session of `prepare`, six steps, and `finish`, kills the owner at a random moment when asked, and classifies the outcome.
- [`harness/nest_fault.py`](harness/nest_fault.py) does the same with the NEST owner of the NEST campaign: a 2000-neuron Brunel network with 4 threads.
- [`harness/soak.py`](harness/soak.py) runs one long session and samples the memory and the open descriptors of both processes every 0.5 s.

## Results

| Scenario | Owner | Trials | Outcome |
| --- | --- | --- | --- |
| Bit flip, client to owner | Python, Rust | 600 each | All detected |
| Bit flip, owner to client | Python, Rust | 600 each | All detected |
| Truncated frame, client to owner | Python, Rust | 180 each | All detected |
| Truncated frame, owner to client | Python, Rust | 180 each | All detected |
| Owner killed at a random moment | Python | 120 | 109 detected, 11 killed after `finish` |
| Owner killed at a random moment | Rust | 120 | 111 detected, 9 killed after `finish` |
| Client killed at a random moment | Python | 120 | The owner retired and exited in all 120 |
| Step stalls three times the time limit | Python | 30 | All detected after 2.04 to 2.14 s, with a 2 s limit |
| Result larger than the frame | Python | 60 | All `indeterminate`, then retired |
| Request larger than the frame | Python, Rust | 60 each | All refused before any write. The session then completed |
| Backend raises | Python | 60 | All `indeterminate`, then retired |
| NEST owner raises inside a step | NEST | 30 | All `indeterminate`, then retired |
| NEST owner killed during a step | NEST | 30 | All detected as `execution_unknown` |
| Long session | Rust, Python | 3 each | See below |

"Detected" means that the client raised a local error or received `indeterminate`, and then retired.
No trial accepted a wrong result.
Of the 3,120 frame trials, 3,119 damaged a frame.
In one trial, the chosen frame index fell after the end of the session.
24 of the damaged frames had the flip in the length prefix.
A larger length made the reader wait until the client time limit.
A smaller length ended the frame early.

### Hypotheses

| Hypothesis | Criterion | Holds |
| --- | --- | --- |
| F1 | No trial accepts a wrong result | yes |
| F2 | Every damaged frame is detected | yes |
| F3 | Every killed client leaves its owner retired and exited | yes |
| F4 | Every stall is detected within the time limit plus 1 s | yes |
| F5 | Oversized results and raising backends end in `indeterminate` and retirement | yes |
| F6 | Oversized requests are refused before any write | yes |
| F7 | In each soak, the memory of client and owner grows by less than 10 percent after the first tenth, and descriptors stay constant | no |

F7 does not hold, and the cause is the harness.
The Rust soak client kept every call time, 8 bytes per call, so its memory grew by 70 to 75 percent over 300,000 calls.
The Python client kept a list of call times and grew by 9 to 12 percent over 60,000 calls.
The owners grew by at most 3.6 percent, and the open descriptors of both processes stayed constant in all six soaks.
The [bounded soak](PROTOCOL-SOAK.md) repeats the soaks with clients that keep a fixed sample of call times.
Its results are in [`results-soak`](results-soak).

### Bounded soak

Three blocks ran a Rust soak of 1,000,000 lockstep calls and a Python soak of 200,000 calls on 23 October 2026, from 05:26 to 05:33 UTC.
[`analyze_soak.py`](analyze_soak.py) writes [`results-soak/analysis.json`](results-soak/analysis.json).

| Soak | Calls | Median call (µs) | Client memory growth after the first tenth | Owner memory growth after the first tenth | Open descriptors |
| --- | --- | --- | --- | --- | --- |
| Rust, block 0 | 1,000,000 | 38.5 | 0.60 % | 0.56 % | constant |
| Rust, block 1 | 1,000,000 | 38.8 | 0 % | 0 % | constant |
| Rust, block 2 | 1,000,000 | 35.5 | 0 % | 0 % | constant |
| Python, block 0 | 200,000 | 483.2 | 0.62 % | 1.92 % | constant |
| Python, block 1 | 200,000 | 485.0 | 0.49 % | 0 % | constant |
| Python, block 2 | 200,000 | 483.4 | 0.41 % | 2.29 % | constant |

S2 holds: no process opened or lost a descriptor.
S1 does not hold, because one Python owner grew by 2.29 percent, above the 2 percent limit.
That growth is not a leak: the owner's memory rose from 23,024 to 23,552 kB during the first 40 percent of the soak and then stayed constant for the remaining 120,000 calls.
The other two Python owners show the same step earlier.
After the first tenth, the Rust processes grew by at most 0.6 percent, and in blocks 1 and 2 not at all.

## What this does not show

- The trials cover private pipes between processes on one computer, not a network.
- A bit flip that SHA-256 cannot detect is possible in principle. No trial found one, and none is expected.
- The time limit decides how fast a lost length prefix is detected.
- The soak call times of the third block are slower because the machine was busy. They are not a property of NCP.

## Protocol 2: NCP 2

[`PROTOCOL-2.md`](PROTOCOL-2.md) was fixed on 2 November 2026 (SHA-256 in [`PROTOCOL-2.sha256`](PROTOCOL-2.sha256)).
It drives NCP 2 sessions between the NCP 2 Python client and a Python or a Rust owner into damaged, truncated, and repeated frames, killed owners and clients, stalls, oversized results and requests, and raising handlers, and it adds three soaks.
Each owner logs every execution before it runs, and each trial compares that log with what the client learned: no step may run twice or out of order, and no step may be reported as executed or not executed against the log.

Before this protocol was fixed, a review of the client against specification 7.6, rule 7 found that both SDKs let a closed connection escape as an input/output error and left the client usable.
Commit `c24ff2f` fixed this defect.

| Path | Content |
| --- | --- |
| [`run2.py`](run2.py), [`analyze2.py`](analyze2.py) | The runner and the analysis of protocol 2 |
| [`harness/relay2.py`](harness/relay2.py) | The relay that flips, truncates, or repeats one NCP 2 frame |
| [`harness/fault_owner2.py`](harness/fault_owner2.py) | The Python owner with injectable faults and an execution log |
| [`harness/fault_client2.py`](harness/fault_client2.py) | One trial: the session, its classification, and the invariants |
| [`harness/soak2.py`](harness/soak2.py) | The soaks, with memory and descriptor samples |

### Results of protocol 2

The 4,170 trials and 9 soaks ran on 2 November 2026 from 20:04 to 20:17 UTC, from the clean commit `6e8944a`, with Python 3.15.0 and Rust 1.99.1, on the computer above.
Every scheduled trial ran.
Other programs were running, with one-minute load averages of 3.0 to 14.6 before a trial, and the computer ran on battery.
Only the detection time of a stall is a time measure.
[`results-2/trials.jsonl`](results-2/trials.jsonl) holds every trial, and [`results-2/analysis.json`](results-2/analysis.json) the analysis.

| Scenario | Owner | Trials | Completed | Ended early | Wrong results |
| --- | --- | ---: | ---: | ---: | ---: |
| Bit flip, client to owner | Python, Rust | 600 each | 0 | 600 each | 0 |
| Bit flip, owner to client | Python, Rust | 600 each | 0 | 600 each | 0 |
| Truncated frame, client to owner | Python, Rust | 180 each | 0 | 180 each | 0 |
| Truncated frame, owner to client | Python, Rust | 180 each | 0 | 180 each | 0 |
| Repeated frame, client to owner | Python / Rust | 90 each | 9 / 13 | 81 / 77 | 0 |
| Repeated frame, owner to client | Python / Rust | 90 each | 12 / 10 | 78 / 80 | 0 |
| Owner killed at a random time | Python / Rust | 120 each | 14 / 88 | 106 / 32 | 0 |
| Client killed at a random time | Python, Rust | 60 each | The owner exited in all 120, after at most 0.037 s | | |
| Step stalls three times the time limit | Python | 30 | 0 | 30 | 0 |
| Result larger than the session bound | Python | 60 | 0 | 60 | 0 |
| Request larger than the session bound | Python, Rust | 60 each | 60 each | 0 | 0 |
| Handler raises | Python, Rust | 60 each | 0 | 60 each | 0 |

| # | Hypothesis | Holds |
| --- | --- | --- |
| E1 | No trial accepts a wrong result. | yes |
| E2 | In every trial, the owner executes each step at most once, in order. | yes |
| E3 | In every trial, what the client learned is true. | yes |
| E4 | Every failure reaches the application as a documented exception. | yes |
| E5 | Every flipped or truncated frame ends the session before it completes. | yes: 3,120 of 3,120 |
| E6 | Every killed client leaves its owner exited within 10 s. | yes: 120 of 120 |
| E7 | Every stall ends with `timeout`, executed `unknown`, within 3 s of the start of the session. | yes: after 2.03 to 2.04 s |
| E8 | Oversized results, raising handlers, and oversized requests end as stated. | yes |
| E9 | In each soak, every call returns the right result, memory grows by less than 10 % after the first tenth, and open descriptors stay constant after the first tenth. | no: see below |

- **Damaged frames.** Of the 2,400 flipped bits, 1,712 were in the JSON region, 396 in the attachments, 212 in the digest, and 80 in the header. Every damaged request ended its session with `bad_frame`, executed `no`. Every damaged response ended the session with a protocol error, or with a timeout when a flip enlarged a length. In both cases, the client reported the last request as possibly executed, and the log showed that it had executed.
- **Repeated frames.** A byte stream does not repeat frames, so these trials test only safety. No step ran twice. When the repeated frame was the last one of the session, the session completed (44 trials). Otherwise the client met a response that did not answer its next request and ended the session with a protocol error. The step that it had just sent was the uncertain one.
- **Killed owners.** A session with the Rust owner takes a few milliseconds, so the kill often came after the session had ended (88 of 120). In every other trial, the last request was reported as possibly executed, and no other step was uncertain.

**A defect of the harness, found after the runs.** The client chose the frame with `random.Random(seed)`, and the relay drew the bit or the cut with a new `random.Random(seed)` from the same seed.
Both first draws came from the same random number, so a flipped bit or a cut fell into the part of the frame range that the frame index selected, unless the first draw of the relay fell beyond the end of the frame.
All 80 flips in a header hit the first frame of a direction, the `open` request or response.
Of those 80 flips, 25 made a length larger, so the session ended with a timeout after 2 s.
No flip hit the header of a step.
The protocol says that one random bit anywhere in the frame is flipped. Every damaged frame was still detected (E5), but these trials did not cover flips in the header of a step, and the positions were not independent of the frame.
[Protocol 3](PROTOCOL-3.md) repeats the trials with independent draws.

E9 does not hold by its criterion, for one sample. In the second soak of the Rust client, the last sample, at 9.30 s of a 9.91 s soak, read 1 open descriptor of the owner instead of 6: the client had finished its 1,000,000 calls, and the owner was exiting. Every other sample of all nine soaks had constant descriptors, every call returned the right result, and memory grew by at most 0.69 % (client) and 0 % (owner) after the first tenth.
The criterion did not exclude samples taken while the processes exit. This protocol is not changed after its runs.

| Soak | Calls | Median call (µs) | Client memory growth | Owner memory growth | Open descriptors, client / owner |
| --- | ---: | ---: | ---: | ---: | --- |
| Python client, Python owner, blocks 0 to 2 | 200,000 | 35.2, 40.2, 40.2 | 0.06 %, 0 %, 0 % | 0 % | 30 / 24 |
| Python client, Rust owner, blocks 0 to 2 | 1,000,000 | 20.5, 20.6, 20.1 | 0.06 %, 0.06 %, 0.19 % | 0 % | 30 / 6 |
| Rust client, Rust owner, blocks 0 to 2 | 1,000,000 | 9.2, 8.8, 9.0 | 0 %, 0.68 %, 0.69 % | 0 % | 8 / 6, and 1 in the last sample of block 1 |

## Protocol 3: NCP 2, with independent draws

[`PROTOCOL-3.md`](PROTOCOL-3.md) was fixed on 2 November 2026 (SHA-256 in [`PROTOCOL-3.sha256`](PROTOCOL-3.sha256)).
It repeats protocol 2 after the fix of the defect above: the relay draws its bit or cut from a seed of its own.
It also leaves the last sample of each soak out of the check of the open descriptors, because that sample can fall while the processes exit.
`run2.py --protocol 3` runs it.

### Results of protocol 3

The 4,170 trials and 9 soaks ran on 2 November 2026 from 20:24 to 20:44 UTC, from the clean commit `27914c6`, with Python 3.15.0 and Rust 1.99.1, on the computer above.
Every scheduled trial ran. Other programs were running, with one-minute load averages of 2.6 to 30.7 before a trial, and the computer ran on battery.
[`results-3/trials.jsonl`](results-3/trials.jsonl) holds every trial, and [`results-3/analysis.json`](results-3/analysis.json) the analysis.
All nine hypotheses hold.

| Scenario | Owner | Trials | Completed | Ended early | Wrong results |
| --- | --- | ---: | ---: | ---: | ---: |
| Bit flip, client to owner | Python, Rust | 600 each | 0 | 600 each | 0 |
| Bit flip, owner to client | Python, Rust | 600 each | 0 | 600 each | 0 |
| Truncated frame, client to owner | Python, Rust | 180 each | 0 | 180 each | 0 |
| Truncated frame, owner to client | Python, Rust | 180 each | 0 | 180 each | 0 |
| Repeated frame, client to owner | Python / Rust | 90 each | 10 / 12 | 80 / 78 | 0 |
| Repeated frame, owner to client | Python / Rust | 90 each | 7 / 15 | 83 / 75 | 0 |
| Owner killed at a random time | Python / Rust | 120 each | 13 / 76 | 107 / 44 | 0 |
| Client killed at a random time | Python, Rust | 60 each | The owner exited in all 120, after at most 0.064 s | | |
| Step stalls three times the time limit | Python | 30 | 0 | 30 | 0 |
| Result larger than the session bound | Python | 60 | 0 | 60 | 0 |
| Request larger than the session bound | Python, Rust | 60 each | 60 each | 0 | 0 |
| Handler raises | Python, Rust | 60 each | 0 | 60 each | 0 |

| # | Hypothesis | Holds |
| --- | --- | --- |
| E1 | No trial accepts a wrong result. | yes |
| E2 | In every trial, the owner executes each step at most once, in order. | yes |
| E3 | In every trial, what the client learned is true. | yes |
| E4 | Every failure reaches the application as a documented exception. | yes |
| E5 | Every flipped or truncated frame ends the session before it completes. | yes: 3,120 of 3,120 |
| E6 | Every killed client leaves its owner exited within 10 s. | yes: 120 of 120 |
| E7 | Every stall ends with `timeout`, executed `unknown`, within 3 s of the start of the session. | yes: after 2.03 to 2.05 s |
| E8 | Oversized results, raising handlers, and oversized requests end as stated. | yes |
| E9 | In each soak, every call returns the right result, memory grows by less than 10 % after the first tenth, and open descriptors stay constant after the first tenth, except in the last sample. | yes |

- **Damaged frames.** Of the 2,400 flipped bits, 1,661 were in the JSON region, 402 in the attachments, 237 in the digest, and 100 in the header. Every frame position of both directions received header flips (7 to 21 each). A damaged request ended its session with `bad_frame`, executed `no`. When a flip made a length larger (24 frames), the receiver waited for bytes that never arrived, and the client ended the session after its 2 s time limit with the request possibly executed. The logs show that the 11 such step requests did not execute, and the 8 such responses answered steps that did. A damaged response otherwise ended the session with a protocol error, and its step had executed.
- **Repeated frames, killed owners, and the other scenarios** behaved as in protocol 2: no step ran twice, and at most the last step that the client sent was uncertain.
- **Soaks.** The median call times vary with the load of the other programs (for example, 20.0 µs in the second Rust soak against 8.7 and 9.4 µs in the others). They are not timing results.

| Soak | Calls | Median call (µs) | Client memory growth | Owner memory growth | Open descriptors, client / owner |
| --- | ---: | ---: | ---: | ---: | --- |
| Python client, Python owner, blocks 0 to 2 | 200,000 | 38.9, 52.9, 34.3 | 0.06 %, 0 %, 0.06 % | 0 %, 0 %, 0.19 % | 30 / 24 |
| Python client, Rust owner, blocks 0 to 2 | 1,000,000 | 20.7, 20.0, 20.5 | 0.06 % each | 0 % | 30 / 6 |
| Rust client, Rust owner, blocks 0 to 2 | 1,000,000 | 9.4, 20.0, 8.7 | 0.69 %, 0 %, 0.67 % | 0 % | 8 / 6 |

## Protocol 4: NCP 2 over sockets and with the Rust client

[`PROTOCOL-4.md`](PROTOCOL-4.md) was fixed on 3 November 2026 (SHA-256 in [`PROTOCOL-4.sha256`](PROTOCOL-4.sha256)).
It runs the scenarios of protocol 3, without the soaks, over a Unix domain socket and over TCP, with the Python client and with a new Rust client ([`harness/rust-client`](harness/rust-client/src/main.rs)), against the Python and the Rust owner: 4,560 trials in three blocks.
The owners run as servers, a relay over sockets ([`harness/relay_socket.py`](harness/relay_socket.py)) changes frames, and after a killed client the trial checks that the owner serves a new session within 10 s.
`run4.py` runs it, and `analyze4.py` applies its criteria.

### Results of protocol 4

The trials ran on 9 November 2026 from 19:16 to 19:30 UTC, from the clean commit `7fb3df8`, with Python 3.15.0 and Rust 1.99.1, on the power adapter, with one-minute load averages of 4.0 to 6.5 before a trial.
[`results-4/trials.jsonl`](results-4/trials.jsonl) holds every trial, and [`results-4/analysis.json`](results-4/analysis.json) the analysis.

Of the 4,560 scheduled trials, 4,554 ended with a result, and in none of them did a criterion of E1 to E8 fail.
Six trials ended without a result. All six were `kill-owner` trials with the Rust owner: five over a Unix domain socket and one over TCP, four with the Python client and two with the Rust client.
In each, the trial's timer had killed the owner, which runs as a server, and the driver's cleanup then sent SIGTERM to the owner's process group while the dead owner was not yet reaped.
macOS answers `killpg` on a group whose only member is a zombie with `EPERM`, which the driver did not catch, so it stopped before it printed the trial's result.
The protocol counts a scheduled trial without a result against every hypothesis, so **formally, none of E1 to E8 holds**.
The defect is in the cleanup of the harness, after the session had ended. It is not a behavior of NCP.
[Protocol 5](#protocol-5-protocol-4-with-a-corrected-cleanup) corrects the cleanup and runs every trial again with new draws.

The six error messages contained the absolute path of the checkout on the benchmark computer.
[`results-4/REDACTION.json`](results-4/REDACTION.json) records its replacement by `<checkout>`.

| Scenario | Owner | Trials with a result | Completed | Ended early | Wrong results |
| --- | --- | ---: | ---: | ---: | ---: |
| Bit flip, client to owner | Python, Rust | 480 each | 0 | 480 each | 0 |
| Bit flip, owner to client | Python, Rust | 480 each | 0 | 480 each | 0 |
| Truncated frame, client to owner | Python, Rust | 180 each | 0 | 180 each | 0 |
| Truncated frame, owner to client | Python, Rust | 180 each | 0 | 180 each | 0 |
| Repeated frame, client to owner | Python / Rust | 120 each | 9 / 10 | 111 / 110 | 0 |
| Repeated frame, owner to client | Python / Rust | 120 each | 15 / 13 | 105 / 107 | 0 |
| Owner killed at a random time | Python / Rust | 240 / 234 | 73 / 193 | 167 / 41 | 0 |
| Client killed at a random time | Python, Rust | 120 each | The owner served a new session in all 240, within 0.006 s | | |
| Step stalls three times the time limit | Python | 120 | 0 | 120 | 0 |
| Result larger than the session bound | Python | 120 | 0 | 120 | 0 |
| Request larger than the session bound | Python, Rust | 120 each | 120 each | 0 | 0 |
| Handler raises | Python, Rust | 120 each | 0 | 120 each | 0 |

Each row adds both bindings and both clients. Of the 1,920 flipped bits, 1,340 were in the JSON region, 295 in the attachments, 205 in the digest, and 80 in the header. Every stall ended with `timeout`, executed `unknown`, after 2.00 to 2.01 s.
A killed owner more often finished the session first with the Rust owner, whose session takes a few milliseconds, than with the Python owner, whose steps sleep 20 ms each.

## Protocol 5: protocol 4 with a corrected cleanup

[`PROTOCOL-5.md`](PROTOCOL-5.md) was fixed on 9 November 2026 (SHA-256 in [`PROTOCOL-5.sha256`](PROTOCOL-5.sha256)), after the results of protocol 4.
It changes two things: the driver's cleanup treats `PermissionError` from `killpg` like `ProcessLookupError` and waits for the owner to exit, and each block is shuffled with the seed 20261109, so the trials draw new kill times, frames, and bits.
Everything else is as in protocol 4. `run4.py --protocol 5` runs it, and `analyze4.py` applies the same criteria.
The same correction went into the cleanup of [`../multi-agent/run.py`](../multi-agent/run.py), whose recorded runs did not meet the race.

### Results of protocol 5

The trials ran on 11 November 2026 from 17:35 to 17:48 UTC, from the clean commit `c08665c`, with Python 3.15.0 and Rust 1.99.1, on battery in High Power mode, with one-minute load averages of 3.5 to 26.9 before a trial.
[`results-5/trials.jsonl`](results-5/trials.jsonl) holds every trial, and [`results-5/analysis.json`](results-5/analysis.json) the analysis.
**Every scheduled trial ran, and all eight hypotheses hold**, in each of the eight combinations of binding, client, and owner.

| Scenario | Owner | Trials | Completed | Ended early | Wrong results |
| --- | --- | ---: | ---: | ---: | ---: |
| Bit flip, client to owner | Python, Rust | 480 each | 0 | 480 each | 0 |
| Bit flip, owner to client | Python, Rust | 480 each | 0 | 480 each | 0 |
| Truncated frame, client to owner | Python, Rust | 180 each | 0 | 180 each | 0 |
| Truncated frame, owner to client | Python, Rust | 180 each | 0 | 180 each | 0 |
| Repeated frame, client to owner | Python / Rust | 120 each | 15 / 20 | 105 / 100 | 0 |
| Repeated frame, owner to client | Python / Rust | 120 each | 17 / 17 | 103 / 103 | 0 |
| Owner killed at a random time | Python / Rust | 240 each | 66 / 198 | 174 / 42 | 0 |
| Client killed at a random time | Python, Rust | 120 each | The owner served a new session in all 240, within 0.004 s | | |
| Step stalls three times the time limit | Python | 120 | 0 | 120 | 0 |
| Result larger than the session bound | Python | 120 | 0 | 120 | 0 |
| Request larger than the session bound | Python, Rust | 120 each | 120 each | 0 | 0 |
| Handler raises | Python, Rust | 120 each | 0 | 120 each | 0 |

| # | Hypothesis | Holds |
| --- | --- | --- |
| E1 | No trial accepts a wrong result. | yes |
| E2 | In every trial, the owner executes each step at most once, in order. | yes |
| E3 | In every trial, what the client learned is true. | yes |
| E4 | Every failure reaches the application as an error that the client's SDK documents. | yes |
| E5 | Every flipped or truncated frame ends the session before it completes. | yes: 2,640 of 2,640 |
| E6 | After every killed client, the owner serves a new session within 10 s. | yes: 240 of 240 |
| E7 | Every stall ends with `timeout`, executed `unknown`, within 3 s of the start of the session. | yes: after 2.00 to 2.01 s |
| E8 | Oversized results, raising handlers, and oversized requests end as stated. | yes |

Each row adds both bindings and both clients. Of the 1,920 flipped bits, 1,309 were in the JSON region, 315 in the attachments, 215 in the digest, and 81 in the header.
With protocols 2 and 3 over pipes, NCP 2 has now met every fault scenario of this campaign over pipes, Unix domain sockets, and TCP, with both clients and both owners, without a wrong result.

## Protocol 6: protocol 5 with revision 7 of the SDKs

[`PROTOCOL-6.md`](PROTOCOL-6.md) was fixed on 18 November 2026 (SHA-256 in [`PROTOCOL-6.sha256`](PROTOCOL-6.sha256)) and pushed in commit `2da9b7f` before its trials.
Protocols 2 to 5 ran with the SDKs before revision 3, which [`PROTOCOL-6.md`](PROTOCOL-6.md) calls revision 2.
Revisions 3 to 7 changed the session rules and the code of the owner and the client, not the frame format.
Protocol 6 runs every trial of protocol 5 again with revision 7 and the seed 20261118.
Its harness is that of protocol 5, ported to the interfaces of revision 7 without a change to what a trial does: [`harness/fault_client6.py`](harness/fault_client6.py), [`harness/fault_owner6.py`](harness/fault_owner6.py), and the Rust client in [`harness/rust-client`](harness/rust-client).
A declined step has the view `declined:CODE`, and the view of a stalled step is `ended:local.timeout:unknown`.
The trial program also gives each server a pipe as its standard input: the Rust echo owner serves until that input closes, and a first smoke run without a terminal found that it exited at once.
`run4.py --protocol 6` runs it, and `analyze4.py` applies the criteria of protocol 5.

### Results of protocol 6

The trials ran on 18 November 2026 from 16:30 to 17:11 UTC, from the clean commit `2da9b7f`, with Python 3.15.0 and Rust 1.99.1, on battery, with one-minute load averages of 3.3 to 22.0 before a trial.
[`results-6/trials.jsonl`](results-6/trials.jsonl) holds every trial, and [`results-6/analysis.json`](results-6/analysis.json) the analysis.
**Every scheduled trial ran, and all eight hypotheses hold**, in each of the eight combinations of binding, client, and owner.

| Scenario | Owner | Trials | Completed | Ended early | Wrong results |
| --- | --- | ---: | ---: | ---: | ---: |
| Bit flip, client to owner | Python, Rust | 480 each | 0 | 480 each | 0 |
| Bit flip, owner to client | Python, Rust | 480 each | 0 | 480 each | 0 |
| Truncated frame, client to owner | Python, Rust | 180 each | 0 | 180 each | 0 |
| Truncated frame, owner to client | Python, Rust | 180 each | 0 | 180 each | 0 |
| Repeated frame, client to owner | Python / Rust | 120 each | 13 / 13 | 107 / 107 | 0 |
| Repeated frame, owner to client | Python / Rust | 120 each | 15 / 11 | 105 / 109 | 0 |
| Owner killed at a random time | Python / Rust | 240 each | 49 / 198 | 191 / 42 | 0 |
| Client killed at a random time | Python, Rust | 120 each | The owner served a new session in all 240, within 0.02 s | | |
| Step stalls three times the time limit | Python | 120 | 0 | 120 | 0 |
| Result larger than the session bound | Python | 120 | 0 | 120 | 0 |
| Request larger than the session bound | Python, Rust | 120 each | 120 each | 0 | 0 |
| Handler raises | Python, Rust | 120 each | 0 | 120 each | 0 |

| # | Hypothesis | Holds |
| --- | --- | --- |
| E1 | No trial accepts a wrong result. | yes |
| E2 | In every trial, the owner executes each step at most once, in order. | yes |
| E3 | In every trial, what the client learned is true. | yes |
| E4 | Every failure reaches the application as an error that the client's SDK documents. | yes |
| E5 | Every flipped or truncated frame ends the session before it completes. | yes: 2,640 of 2,640 |
| E6 | After every killed client, the owner serves a new session within 10 s. | yes: 240 of 240 |
| E7 | Every stall ends with `local.timeout`, executed `unknown`, within 3 s of the start of the session. | yes: after 2.00 to 2.13 s |
| E8 | Oversized results, raising handlers, and oversized requests end as stated. | yes |

Each row adds both bindings and both clients. Of the 1,920 flipped bits, 1,300 were in the JSON region, 321 in the attachments, 219 in the digest, and 80 in the header.
Revision 7 of the SDKs has now met every fault scenario of protocol 5 over Unix domain sockets and TCP, with both clients and both owners, without a wrong result. It has not run over pipes, which protocols 2 and 3 covered with revision 2, or over the Zenoh binding, where a lost or repeated message is part of normal operation.

## Protocol 7: revision 7 over the Zenoh binding

[`PROTOCOL-7.md`](PROTOCOL-7.md) was fixed on 18 November 2026 (SHA-256 in [`PROTOCOL-7.sha256`](PROTOCOL-7.sha256)) and pushed in commit `0249229` before its trials.
Protocols 2 to 6 ran over links that deliver each frame once and in order, where the kept response, the repeat of a request after a time limit, and the rules for a lost session never act.
Protocol 7 runs sessions of the revision 7 Python client against the Python and Rust owners of the Zenoh binding, each owner in its own process with an execution log.
Each trial injects one of two fault classes.
In the network class, the client channel drops, duplicates, or delays a query or a reply, replays an earlier request or the `open`, or applies two such faults to two requests.
In the crash class, the trial kills the owner around the first sending of a request, and either restarts it or leaves it down.
[`harness/zenoh_fault7.py`](harness/zenoh_fault7.py) runs one trial, [`run7.py`](run7.py) runs the schedule, and [`analyze7.py`](analyze7.py) applies the criteria.

### Results of protocol 7

The 960 trials ran on 18 November 2026 from 19:52 to 20:13 UTC, from the clean commit `0249229`, on battery, with one-minute load averages of 2.0 to 15.1 before a trial.
[`results-7/trials.jsonl`](results-7/trials.jsonl) holds every trial, and [`results-7/analysis.json`](results-7/analysis.json) the analysis.
**Every scheduled trial ran, and all six hypotheses hold**, with both owners.

| Scenario | Trials for each owner | Completed | Ended early |
| --- | ---: | ---: | ---: |
| Query dropped, reply dropped, query duplicated, reply delayed | 60 each | all | none |
| Earlier request replayed, `open` replayed | 60 each | all | none |
| Two of these faults on two requests | 60 | all | none |
| Owner killed and started again | 30 | 5 (Python), 4 (Rust) | 25, 26: each with `session_expired`, possibly executed |
| Owner killed and not started again | 30 | none | 30: each with `local.timeout`, possibly executed |

| # | Hypothesis | Holds |
| --- | --- | --- |
| E1 | No trial accepts a wrong result. | yes |
| E2 | In every trial, the owner executes each step at most once, in order. | yes |
| E3 | In every trial, what the client learned about each step is true, and at most one step is uncertain. | yes |
| E4 | Every failure reaches the application as an error that the client's SDK documents. | yes |
| Z1 | Every trial with faults of the network only completes, with every fault applied. | yes: 840 of 840 |
| Z2 | Every trial with a killed owner that is not started again ends early. | yes: 60 of 60 |

A session completed after a restart when the owner died before the `open` or after the last step.
Of the steps whose verdict was "possibly executed", 38 followed a restart and 46 followed a kill.
The execution log agreed with every verdict of the client.
This is the first fault campaign of NCP 2 over a link that loses, repeats, delays, and replays messages.
It covers the Python client on one computer, over the loopback interface, without a router.
The binding tests cover the Rust client of the binding.

## Protocols 8 and 9: protocols 6 and 7 with the speed changes of the SDKs

On 19 November 2026, commit `9df6b71` made both SDKs faster without a change of the frame format, of a rule, or of a verdict ([comparison protocol 5](../comparison/PROTOCOL-5.md), section 2). The change touches the client, the owner, and the Python frame decoder.
[`PROTOCOL-8.md`](PROTOCOL-8.md) repeats protocol 6, and [`PROTOCOL-9.md`](PROTOCOL-9.md) repeats protocol 7, with the changed SDKs and the seed 20261121. Both were fixed and pushed in commit `7a9d7a9` before their trials (SHA-256 in [`PROTOCOL-8.sha256`](PROTOCOL-8.sha256) and [`PROTOCOL-9.sha256`](PROTOCOL-9.sha256)).
`run4.py --protocol 8` and `run7.py --protocol 9` ran them, and `analyze4.py` and `analyze7.py` applied the criteria of protocols 6 and 7.

### Results of protocols 8 and 9

Both ran on 19 November 2026 from the clean commit `47a61a4`, on the power adapter: protocol 8 from 01:27 to 01:40 UTC, and protocol 9 from 01:40 to 02:02 UTC. The one-minute load averages before a trial were 2.8 to 12.1 and 2.6 to 13.4.
[`results-8/`](results-8/analysis.json) and [`results-9/`](results-9/analysis.json) hold every trial and the analyses.
**Every scheduled trial ran, and every hypothesis holds: E1 to E8 in all 4,560 trials of protocol 8, and E1 to E4, Z1, and Z2 in all 960 trials of protocol 9.**

| Scenario of protocol 8 | Owner | Trials | Completed | Ended early | Wrong results |
| --- | --- | ---: | ---: | ---: | ---: |
| Bit flip, client to owner, and owner to client | Python, Rust | 960 each | 0 | 960 each | 0 |
| Truncated frame, both directions | Python, Rust | 360 each | 0 | 360 each | 0 |
| Repeated frame, client to owner | Python / Rust | 120 each | 17 / 15 | 103 / 105 | 0 |
| Repeated frame, owner to client | Python / Rust | 120 each | 11 / 16 | 109 / 104 | 0 |
| Owner killed at a random time | Python / Rust | 240 each | 41 / 209 | 199 / 31 | 0 |
| Client killed at a random time | Python, Rust | 120 each | The owner served a new session in all 240 | | |
| Step stalls, result larger than the bound | Python | 120 each | 0 | 120 each | 0 |
| Request larger than the session bound | Python, Rust | 120 each | 120 each | 0 | 0 |
| Handler raises | Python, Rust | 120 each | 0 | 120 each | 0 |

Of the 1,920 flipped bits, 1,309 were in the JSON region, 313 in the attachments, 207 in the digest, and 91 in the header.
In protocol 9, every trial with faults of the network only completed (840 of 840). Every trial with an owner killed and not started again ended early with `local.timeout`, possibly executed (60 of 60). After a restart of the owner, 6 of 60 sessions completed, and 44 steps ended with `session_expired`, possibly executed. The execution log agreed with every verdict of the client.
The changed SDKs thus meet every fault scenario of protocols 6 and 7 again, with 5,520 trials and no wrong result.

## Protocols 10 and 11: December 2026 hardened and optimized SDKs

[`PROTOCOL-10.md`](PROTOCOL-10.md) repeats protocol 6 (4,560 trials over Unix domain sockets and TCP), and [`PROTOCOL-11.md`](PROTOCOL-11.md) repeats protocol 7 (960 trials over Zenoh) on commit `c07127c` (SHA-256 digests in [`PROTOCOL-10.sha256`](PROTOCOL-10.sha256) and [`PROTOCOL-11.sha256`](PROTOCOL-11.sha256)).

### Results of protocols 10 and 11

Both ran on 15 December 2026 on the clean commit `c07127c` (`worktree_clean = true`), on the power adapter. [`results-10/analysis.json`](results-10/analysis.json) and [`results-11/analysis.json`](results-11/analysis.json) hold every trial and analysis.
**Every scheduled trial ran, and every hypothesis holds: E1 to E8 in all 4,560 trials of protocol 10, and E1 to E4, Z1, and Z2 in all 960 trials of protocol 11 (0 wrong results, 0 steps run twice, 0 false verdicts).**

<a href="../../docs/figures/ncp2/ncp2-reliability-faults-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../docs/figures/ncp2/ncp2-reliability-faults-dark.svg">
  <img src="../../docs/figures/ncp2/ncp2-reliability-faults-light.svg" alt="Of 9,330 step schedules, 841 have no step report. The owner logged starts for 3,611 of 4,296 uncertain steps. A start need not imply completion." width="860">
</picture>
</a>

- **Protocol 10 (4,560 trials, Unix sockets and TCP):** 1,920 bit flips (`json`: 1,302, `attachments`: 343, `digest`: 201, `header`: 74), 720 truncations, 480 duplicates, 480 owner kills, 240 client kills (owner served a new session in all 240/240), 240 backend exceptions, 240 oversize requests, 120 oversize responses, and 120 stalls (max 2.0111 s against 2.0 s limit). Zero violations across E1–E8.
- **Protocol 11 (960 trials, Zenoh binding):** all **840 of 840** network-only fault trials (`delay-reply`, `drop-query`, `drop-reply`, `duplicate-query`, `replay-open`, `replay-request`, and `two-faults`, 120 each across Rust and Python owners) completed cleanly. All 60/60 `kill-owner` trials ended early (`45` mid-flight `local.timeout:unknown`). All 60/60 `restart-owner` trials matched the owner execution log (`7` completed cleanly when restarted outside an active step, `47` mid-flight `session_expired:unknown`). Zero violations across E1–E4, Z1, and Z2.

## Protocol 12: pipes and bounded soaks on the December 2026 SDKs

[`PROTOCOL-12.md`](PROTOCOL-12.md) repeats [protocol 3](PROTOCOL-3.md) over private pipes (4,170 fault trials plus 9 bounded soaks totaling 6,600,000 calls) on the December 2026 hardened and optimized revision 7 SDKs (SHA-256 in [`PROTOCOL-12.sha256`](PROTOCOL-12.sha256)).
Its harness ([`harness/fault_owner12.py`](harness/fault_owner12.py), [`harness/fault_client12.py`](harness/fault_client12.py), and [`harness/soak12.py`](harness/soak12.py)) ports the protocol 3 pipe harness to revision 7 interfaces without changing any trial or soak rule.

### Results of protocol 12

Protocol 12 ran on 16 December 2026 on clean commit `93fa84a` (`worktree_clean = true`), on the power adapter.
[`results-12/trials.jsonl`](results-12/trials.jsonl) holds all 4,179 records, and [`results-12/analysis.json`](results-12/analysis.json) holds the analysis.
**Every scheduled trial and soak ran, and all nine hypotheses hold (E1 to E9): 0 wrong results, 0 steps run twice, 0 false verdicts, 3,120 of 3,120 flipped or truncated frames caught, and 120 of 120 killed clients left owners exited.**

- **Damaged and duplicate frames (pipes):** 2,400 bit flips (`json`: 1,657, `attachments`: 393, `digest`: 265, `header`: 85) and 720 truncations all ended early (`3,120/3,120`, 0 wrong). Across 360 duplicate-frame trials, 43 completed when the repeated frame fell after the last step, and 317 ended early (0 steps run twice).
- **Kills, stalls, bounds, and backend errors:** 240 owner kills (`36/120` Rust owners finished before kill, `120/120` Python and `84/120` Rust ended early), 120 client kills (`120/120` owners exited), 120 oversize requests (all 120 refused before sending and completed), 60 oversize responses, 120 backend exceptions, and 30 stalls (`max 2.2749 s` against the 2.0 s limit, `ended:local.timeout:unknown`).
- **Bounded soaks (6,600,000 calls across 9 sessions):** every call returned the exact expected body, open descriptors stayed constant across every sample after the first tenth (excluding the final exit sample), and resident memory grew by **+0.00%** in all Rust–Rust and Python–Python sessions and at most **+0.06%** in Python–Rust sessions.

| Soak (protocol 12, `93fa84a`) | Calls per block | Client memory growth (blocks 0–2) | Owner memory growth (blocks 0–2) | Open descriptors, client / owner |
| --- | ---: | --- | --- | --- |
| Python client, Python owner | 200,000 | +0.00 %, +0.00 %, +0.00 % | +0.00 %, +0.00 %, +0.00 % | 31 / 27 |
| Python client, Rust owner | 1,000,000 | +0.06 %, +0.06 %, +0.06 % | +0.00 %, +0.00 %, +0.00 % | 31 / 6 |
| Rust client, Rust owner | 1,000,000 | +0.00 %, +0.00 %, +0.00 % | +0.00 %, +0.00 %, +0.00 % | 8 / 6 |

Together, protocols 10, 11, and 12 cover **9,690 real-process fault trials** across pipes, Unix domain sockets, TCP, and Zenoh plus **6,600,000 bounded-soak calls** on the December 2026 SDKs. Among the 8,489 schedules with a step report, none of the 35,815 reports contradicted the checked start rules. The 360 client kills and the 841 other trials without step reports cannot test that comparison.

