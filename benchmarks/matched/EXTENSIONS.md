# Two separate schedules for matched local calls

These studies use the [trial rules](PROTOCOL.md), not the old timings. Run each in a new directory. Each has its own pilot and six fresh blocks. Use the same seed formula, sorted configuration IDs, clocks, process limits, adverse checks, failure accounting and descriptive statistics. Never pool these observations with each other or with the shared-world trials.

## Topology

Can several independent kernels feed several worlds without changing the response at any tick? Verify **every** ordered input edge and each kernel and world receipt. One mismatch, missing outcome or failed process fails the schedule.

Use local callbacks in both SDKs. Use a 1 ms simulated step, zero lag and a complete bipartite graph. One kernel exposes one named neuron. All contributions to a world target the same part. Use 1 kernel and 8 worlds, 8 and 1, then 8 and 8. Run with one and four workers. Use direct integer arithmetic as a lower bound without receipts, barriers or threads. Use six independently shuffled blocks, 100 warm-ups and 1,000 measured ticks. That gives 108 trials and 108,000 measured ticks. Pilot at 2 kernels and 3 worlds with 2 warm-ups and 7 measured ticks, seed 73.

At tick `t` (starting at 1), kernel `i` produces `s + t + i`. World `j` returns `j + Σ (i + 1) × count[i]`. Owner indices start at zero. Each response identity is the integer returned, formatted as 64 hexadecimal digits. These are local fixtures, not frame digests. Check the owner names, stamps, counts and identities against deterministic inputs. Retain the ordered digest of the tick, kernel counts and world values. Pair the four-worker measurement with one worker. Throughput counts completed ticks and world outputs. This is scheduler cost without a simulator or a transport. It cannot establish scientific correctness or parallel speedup for an application.

## Python spike comparison

Does the **H5 ordering** from [comparison protocol 1](../comparison/PROTOCOL.md) hold with the current SDK and full content checks? The registered decision requires the Python SDK over a pipe to have a lower within-run median than **each** plain gRPC link (Unix and TCP) and plain HTTP/1.1 over TCP, at each of 0, 127 and 1,788 spikes, **in every block**. A tie fails. Keep every block and all nine comparisons. A failed schedule gives no decision. ZeroMQ is not part of H5. This does not test R1.

Use the original Python echo owner, fixed spike generator and competitor payloads. Use separate processes and persistent links. Add Python SDK over Unix and TCP, plus gRPC over Unix and TCP and HTTP over TCP with the original message SHA-256 check. These five controls are descriptive. Compare the digest-enabled variants on matching links. They do not add SDK exchange semantics. The plain controls do not check message digests.

Use six blocks and 500 warm-up calls followed by 5,000 measured calls: 162 trials and 810,000 measured calls. The original spike generator is fixed, not reseeded by block. Pilot at 13 spikes, 2 warm-ups and 7 measured calls. Check the count-only reply at zero spikes. Otherwise check every array byte, type and shape, or the entire binary echo including its header. The SDK checks response identity. The independent output trace digest covers the checked call index and spike count, not a second copy of the arrays. Throughput counts calls and spikes. As in the old Python harness, use index `round((n−1) × q)` on the sorted samples, with ties to even. Do not substitute nearest rank for this study.

This is a new comparison. The old clients checked lengths instead of all spike bytes. The added checks, new tools, run count, stop policy and process management prevent a direct attribution to SDK changes alone.
