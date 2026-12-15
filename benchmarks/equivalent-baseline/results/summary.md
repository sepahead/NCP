# Equivalent-semantics baseline summary

Commit `c07127c9e5ca` (clean: `True`), Python `3.15.0`, `rustc 1.99.1 (58cf8f9c3 2026-10-13)`.

## Implementation code size (SLOC, excluding blanks and comments)

| Stack | L0 raw | L1 +SHA-256 | L2 +at-most-once/verdicts | L3 +transcript & verify |
| --- | ---: | ---: | ---: | ---: |
| Python DIY (cumulative SLOC) | 17 | 26 | 160 | 215 |
| Rust DIY (cumulative SLOC) | 16 | 39 | 289 | 370 |

## Median call latency across blocks (microseconds)

| Language | Transport | Layer | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Rust | pipe | L0 raw | 4.25 | 7.17 | 8.33 | 152.08 |
| Rust | pipe | L1 +SHA-256 | 4.50 | 7.96 | 24.12 | 890.50 |
| Rust | pipe | L2 +at-most-once/verdicts | 7.96 | 9.62 | 29.04 | 905.92 |
| Rust | pipe | L3 +hash-chained transcript | 8.04 | 8.96 | 31.79 | 1013.25 |
| Rust | pipe | NCP 2 (core) | 9.54 | 14.58 | 32.92 | 927.33 |
| Rust | pipe | NCP 2 + transcript | 9.75 | 15.12 | 33.33 | 1037.29 |
| Python | pipe | L0 raw | 9.04 | 9.12 | 10.67 | 186.00 |
| Python | pipe | L1 +SHA-256 | 11.17 | 9.54 | 25.67 | 847.38 |
| Python | pipe | L2 +at-most-once/verdicts | 18.21 | 19.62 | 41.00 | 870.25 |
| Python | pipe | L3 +hash-chained transcript | 23.46 | 20.33 | 38.46 | 947.79 |
| Python | pipe | NCP 2 (core) | 33.92 | 61.83 | 71.46 | 849.42 |
| Python | pipe | NCP 2 + transcript | 42.92 | 61.29 | 79.75 | 965.50 |
| Python | zmq-ipc | L0 raw | 56.00 | 57.42 | 79.29 | 1030.42 |
| Python | zmq-ipc | L1 +SHA-256 | 58.42 | 60.38 | 100.00 | 1708.58 |
| Python | zmq-ipc | L2 +at-most-once/verdicts | 67.92 | 70.54 | 111.62 | 1710.29 |
| Python | zmq-ipc | L3 +hash-chained transcript | 68.33 | 70.50 | 114.00 | 1771.08 |

## NCP 2 / DIY equivalent-semantics latency ratios (< 1.00 means NCP 2 is faster)

| Comparison | N = 0 | N = 127 | N = 1788 | N = 87381 |
| --- | ---: | ---: | ---: | ---: |
| Rust NCP 2 / Rust DIY L2 (pipe) | 1.199x | 1.515x | 1.133x | 1.024x |
| Rust NCP 2+Tap / Rust DIY L3 (pipe) | 1.212x | 1.688x | 1.048x | 1.024x |
| Python NCP 2 / Python DIY L2 (pipe) | 1.863x | 3.151x | 1.743x | 0.976x |
| Python NCP 2+Tap / Python DIY L3 (pipe) | 1.829x | 3.014x | 2.074x | 1.019x |
| Python NCP 2 (pipe) / Python DIY L2 (ZeroMQ IPC) | 0.499x | 0.877x | 0.640x | 0.497x |
| Python NCP 2+Tap (pipe) / Python DIY L3 (ZeroMQ IPC) | 0.628x | 0.869x | 0.700x | 0.545x |
