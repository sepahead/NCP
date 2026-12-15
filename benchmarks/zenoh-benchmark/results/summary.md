# Zenoh binding benchmark summary

Commit `c07127c9e5ca` (clean: `True`), Python `3.15.0`, `rustc 1.99.1 (58cf8f9c3 2026-10-13)`.

## Median call latency across blocks (microseconds)

| Arm | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| NCP 2 over Zenoh (Rust -> Rust) | 65.12 | 69.92 | 93.17 | 1127.71 |
| Raw Zenoh, TCP (Rust -> Rust) | 52.50 | 53.92 | 56.33 | 366.92 |
| Raw Zenoh + SHA-256, TCP (Rust -> Rust) | 52.62 | 54.83 | 76.96 | 1091.62 |
| NCP 2 over TCP byte-stream (Rust -> Rust) | 26.75 | 30.96 | 51.71 | 962.54 |
| NCP 2 over Zenoh (Python -> Python) | 137.50 | 161.25 | 176.71 | 886.25 |
| Raw Zenoh, TCP (Python -> Python) | 62.50 | 62.38 | 65.79 | 145.62 |
| Raw Zenoh + SHA-256, TCP (Python -> Python) | 65.08 | 68.71 | 86.42 | 805.75 |
| NCP 2 over TCP byte-stream (Python -> Python) | 44.62 | 66.17 | 80.08 | 890.58 |
| NCP 2 over Zenoh (Python -> Rust) | 105.38 | 120.46 | 143.21 | 1175.67 |
| NCP 2 over Zenoh (Rust -> Python) | 83.96 | 93.96 | 114.58 | 1092.58 |

## Overhead ratios (and added latency in microseconds)

| Comparison | N = 0 | N = 127 | N = 1788 | N = 87381 |
| --- | ---: | ---: | ---: | ---: |
| Rust: NCP 2 Zenoh / Raw Zenoh + SHA-256 | 1.24x (+12.5 us) | 1.28x (+15.1 us) | 1.21x (+16.2 us) | 1.03x (+36.1 us) |
| Rust: NCP 2 Zenoh / NCP 2 TCP | 2.43x (+38.4 us) | 2.26x (+39.0 us) | 1.80x (+41.5 us) | 1.17x (+165.2 us) |
| Python: NCP 2 Zenoh / Raw Zenoh + SHA-256 | 2.11x (+72.4 us) | 2.35x (+92.5 us) | 2.04x (+90.3 us) | 1.10x (+80.5 us) |
| Python: NCP 2 Zenoh / NCP 2 TCP | 3.08x (+92.9 us) | 2.44x (+95.1 us) | 2.21x (+96.6 us) | 1.00x (-4.3 us) |
