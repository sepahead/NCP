# Equivalent-semantics layered baseline

**How long did each layer take on the same link?** The smaller comparison programs add a digest, a saved reply with verdicts, then a transcript.
The measurements cover specific operations, not equivalence under every failure or every application contract.
Compare pipe with pipe before considering a program that also changes transport.

Each DIY stack adds one semantic layer at a time (fixed in [`PROTOCOL.md`](PROTOCOL.md), SHA-256 `51f7fa0ff8d9f66f6fc760dfd499df403ebbc15e73b3ef0d56ceda068a8ec8b4`):

- **L0**: raw framing only (no digest, no idempotency, no verdicts, no transcript).
- **L1**: L0 + per-frame SHA-256 digest check on both ends.
- **L2**: L1 + opening-scoped at-most-once kept-response cache + explicit `YES`/`NO`/`UNKNOWN` verdicts.
- **L3**: L2 + append-only hash-chained transcript written on disk and offline-verified.

## Results (`results/`)

Ran on 15 December 2026 on commit `c07127c` (`worktree_clean = true`), Apple M4 Max, macOS 26.5.1, Python 3.15.0, and Rust 1.99.1 (192 runs in 3 randomized blocks, 0 disturbed runs). Full data is in [`results/summary.md`](results/summary.md) and [`results/analysis.json`](results/analysis.json). Each call returns `N` spikes (12 bytes per spike: ~16 B, 1.5 KiB, 21 KiB, and 1 MiB).

<a href="../../docs/figures/ncp2/ncp2-latency-comparison-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../docs/figures/ncp2/ncp2-latency-comparison-dark.svg">
  <img src="../../docs/figures/ncp2/ncp2-latency-comparison-light.svg" alt="Three-panel benchmark comparison on commit c07127c; Panel B shows the equivalent-semantics layered baseline (L0 to L3 DIY vs NCP 2 core and NCP 2 + Tap at 0 and 1,788 spikes per call)." width="860">
</picture>
</a>

### Custom DIY code size (SLOC, excluding blanks and comments)

| Stack | L0 raw | L1 +SHA-256 | L2 +at-most-once/verdicts | L3 +transcript & verify |
| --- | ---: | ---: | ---: | ---: |
| Python DIY (cumulative SLOC) | 17 | 26 | 160 | 215 |
| Rust DIY (cumulative SLOC) | 16 | 39 | 289 | 370 |

### Median call latency across blocks (µs)

| Language | Transport | Layer | 0 spikes/call (~16 B) | 127 spikes/call (1.5 KiB) | 1,788 spikes/call (21 KiB) | 87,381 spikes/call (1 MiB) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Rust | pipe | L0 raw | 4.25 | 7.17 | 8.33 | 152.08 |
| Rust | pipe | L1 +SHA-256 | 4.50 | 7.96 | 24.12 | 890.50 |
| Rust | pipe | L2 +at-most-once/verdicts | 7.96 | 9.62 | 29.04 | 905.92 |
| Rust | pipe | L3 +hash-chained transcript | 8.04 | 8.96 | 31.79 | 1,013.25 |
| Rust | pipe | **NCP 2 (core)** | **9.54** | **14.58** | **32.92** | **927.33** |
| Rust | pipe | **NCP 2 + transcript** | **9.75** | **15.12** | **33.33** | **1,037.29** |
| Python | pipe | L0 raw | 9.04 | 9.12 | 10.67 | 186.00 |
| Python | pipe | L1 +SHA-256 | 11.17 | 9.54 | 25.67 | 847.38 |
| Python | pipe | L2 +at-most-once/verdicts | 18.21 | 19.62 | 41.00 | 870.25 |
| Python | pipe | L3 +hash-chained transcript | 23.46 | 20.33 | 38.46 | 947.79 |
| Python | pipe | **NCP 2 (core)** | **33.92** | **61.83** | **71.46** | **849.42** |
| Python | pipe | **NCP 2 + transcript** | **42.92** | **61.29** | **79.75** | **965.50** |
| Python | zmq-ipc | L2 +at-most-once/verdicts | 67.92 | 70.54 | 111.62 | 1,710.29 |
| Python | zmq-ipc | L3 +hash-chained transcript | 68.33 | 70.50 | 114.00 | 1,771.08 |

### Ratios (`< 1.00x` means NCP 2 is faster)

| Comparison | 0 spikes/call (~16 B) | 127 spikes/call (1.5 KiB) | 1,788 spikes/call (21 KiB) | 87,381 spikes/call (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| Rust NCP 2 / Rust DIY L2 (pipe) | 1.20x | 1.52x | 1.13x | 1.02x |
| Rust NCP 2+Tap / Rust DIY L3 (pipe) | 1.21x | 1.69x | 1.05x | 1.02x |
| Python NCP 2 / Python DIY L2 (pipe) | 1.86x | 3.15x | 1.74x | 0.98x |
| Python NCP 2+Tap / Python DIY L3 (pipe) | 1.83x | 3.01x | 2.07x | 1.02x |
| Python NCP 2 (pipe) / Python DIY L2 (ZeroMQ IPC) | 0.50x | 0.88x | 0.64x | 0.50x |
| Python NCP 2+Tap (pipe) / Python DIY L3 (ZeroMQ IPC) | 0.63x | 0.87x | 0.70x | 0.55x |

## Reproduce

Use the recorded commit and its toolchain for a historical repeat. Set `PYTHON` to the intended interpreter and `OUT` to a new directory outside the checkout.

```sh
python3 -s benchmarks/equivalent-baseline/run.py "$OUT" --python "$PYTHON"
python3 -s benchmarks/equivalent-baseline/analyze.py "$OUT"
```
