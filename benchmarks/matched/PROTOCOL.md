# Matched local calls: protocol 1

This is a new study, not another block of [comparison protocol 6](../comparison/PROTOCOL-6.md).
Freeze this file, the worker sources, dependencies, and order before the measured run.
Write to a new directory. Keep failures. Do not revise the protocol after seeing timings.

## Questions and decision rules

1. Does every completed call match the direct reference, including every lane at the correct tick? One mismatch, missing report, timeout or failed process fails the schedule.
2. What does a checked step cost relative to a direct call and to a smaller protocol on **the same carrier**? Report paired differences and ratios. Do not select a fastest arm or infer a population ranking.
3. How does the cost change with fan-in and fan-out? Compare the same layers and carriers across shapes. Do not equate lanes to processes.

## Work and controls

Use one client, one live world, one authority, and one call in flight. The client sends a list of integers: the zero-based tick `t`, then `n` inputs `s + t + i`, for `i = 0 .. n-1`. The owner checks the exact tick, types, count, order and values. Start at `x = s`. Increase `x` by the sum of the inputs once. Return `[t, x + (t+1), …, x + m(t+1)]`. The client checks the tick and each of the `m` channels. A different implementation computes the reference directly:

```
x(t) = s + (t + 1) × (n × s + n × (n − 1) / 2) + n × t × (t + 1) / 2
```

Use integer arithmetic. Prepare inputs and reference before timing. Check responses during timing, including warm-up. Hash the observed ordered integers after timing (unsigned 64-bit little endian, including the tick and warm-up). Recompute the expected digest independently in the reader. This cross-check supplements, and does not replace, the full comparison. It is not a transcript or evidence of durable effects.

The four `(n,m)` settings are `(1,1)`, `(1,64)`, `(64,1)`, `(64,64)`. One message carries each batch. This measures a shared-clock step, not competing authorities, a network of robots, a neural simulation, a scheduler or independently stalled subscribers.

- **Direct** calls the same validating transition without serialization, in process. This is a cost reference, not equivalent delivery.
- **SHA** uses compact JSON with a SHA-256 suffix verified before parsing, in both directions. It has no exchange chain, replay cache or opening. The application checks do not implement these guarantees.
- **DIY** uses the historical [Python layer 2](../equivalent-baseline/harness/python/diy_protocol.py) with the same transition under its `spikes` dispatch name. It adds a nonce, sequence, chained acknowledgement, retained reply and verdicts. It is not equivalent to the full SDK on malformed input, exceptions, negotiation or recovery.
- **SDK** uses the repository client and owner with digests on. Compare carriers under these same exchange semantics. **Checked** adds the negotiated typed queue and a 60 s owner lease with one reserved slot, in process. Compare this bundle with the ordinary in-process SDK, not with an untyped remote baseline.

Python runs SHA, DIY and SDK in process and across separate processes over TCP, gRPC unary bytes, ZeroMQ REQ/REP, and Zenoh queries. Rust runs SHA and SDK in process and across processes over TCP and iceoryx2. Both also run direct and checked. All sockets use IPv4 loopback. TCP wraps messages in a 4-byte length for **all** layers. These adapters measure the specified carrier plus the selected layer, not the standard byte-stream or production Zenoh binding. The iceoryx2 pair uses the binding and its raw benchmark mode with the same wait policy. No transcript, TLS, authentication, persistent state, injected faults or application retries. No comparison with ROS, MUSIC, wireless or multi-host traffic. Keep fault tests and simulation checks separate.

## Schedule and checks

Before timing, run unit and adverse tests in ordinary and optimized Python. Hold out a different seed and an asymmetric shape for smoke tests. Verify the plan, including disallowed extras and duplicates. Pilot one fresh process per arm at `(3,5)`, seed `73`, 2 warm-up and 7 measured calls. A partial setup trial may exercise fewer arms. Never combine pilots with the measured study.

On a clean committed revision, run six blocks sequentially. Use `s = 1009 + 97 × block`, blocks 0 through 5. Pair the same seed and input order across arms. Shuffle sorted configuration IDs in each block with one Python `Random(20261227)` stream. Start fresh processes for each setting in each block. Use 120 warm-up calls followed by 1,200 measured calls in the same session. This is 600 trials, 720,000 measured calls. Write the full schedule before starting the first trial.

Use a dedicated quiet window. Record host, toolchain, package versions, revision, initial and final source identities, load before and after each trial. Do not discard runs for load, timing or outliers. Allow 30 seconds for startup and another 30 for each process to finish. Stop the affected trial on failure, record the phase and keep the other trials. Stop the campaign after three failed trials. Never replace a failed trial. A missing trial, bad digest, changed source, invalid measurement or incomplete schedule prevents a complete result. Execution after a failed call may be unknown. Do not count it as zero starts. This protocol is descriptive and does not retest H5, a deadline or a reliability target.

## Statistics

Time from call entry through full reply validation with `perf_counter_ns` (Python) or `Instant` (Rust). Use the monotonic duration of the whole measured loop for throughput. Exclude preparation, opening, warm-up, digest of checked outputs, close and process startup. Retain nanosecond samples. Report arithmetic mean, sample standard deviation, nearest-rank p50 and p99 per run and calls per elapsed second. Also report output lanes per second. Record whole-process peak resident memory separately for client and server, including setup and fixtures. Do not add peaks or attribute them to the SDK alone.

The statistical unit is a fresh trial, not a tick. Summarize each metric over six runs with the mean, sample standard deviation, median and range. Pair by block before summarizing p50 differences and ratios. The range is a descriptive measure of spread. With six independent identically distributed continuous draws it would cover the population median with probability `1 − 2/2^6`. Same-host drift can violate that premise. Do not interpret the range as a confidence guarantee, or pool calls across runs.
