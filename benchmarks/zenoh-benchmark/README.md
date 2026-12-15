# Zenoh binding benchmark

This benchmark measures the optional NCP 2 Zenoh binding (`sepahead-ncp-zenoh` / `ncp_zenoh`) against raw Zenoh query/reply (plain and +SHA-256) and NCP 2 over raw TCP byte-streams, in Rust, in Python, and across languages (Python↔Rust), over loopback TCP in peer mode (fixed in [`PROTOCOL.md`](PROTOCOL.md), SHA-256 `7a945e54fe4d43e7d5d4fe94861b62072af158299ef6fbd1d5fa5894f95fb235`).

## Results (`results/`)

Ran on 15 December 2026 on commit `c07127c` (`worktree_clean = true`), Apple M4 Max, macOS 26.5.1, Python 3.15.0, Rust 1.99.1; 120 runs in 3 randomized blocks, 0 disturbed runs. Full data: [`results/summary.md`](results/summary.md) and [`results/analysis.json`](results/analysis.json).

### Median call latency across blocks (µs)

| Arm | N = 0 | N = 127 | N = 1,788 | N = 87,381 (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| **NCP 2 over Zenoh (Rust → Rust)** | **65.12** | **69.92** | **93.17** | **1,127.71** |
| Raw Zenoh, TCP (Rust → Rust) | 52.50 | 53.92 | 56.33 | 366.92 |
| Raw Zenoh + SHA-256, TCP (Rust → Rust) | 52.62 | 54.83 | 76.96 | 1,091.62 |
| NCP 2 over TCP byte-stream (Rust → Rust) | 26.75 | 30.96 | 51.71 | 962.54 |
| **NCP 2 over Zenoh (Python → Python)** | **137.50** | **161.25** | **176.71** | **886.25** |
| Raw Zenoh, TCP (Python → Python) | 62.50 | 62.38 | 65.79 | 145.62 |
| Raw Zenoh + SHA-256, TCP (Python → Python) | 65.08 | 68.71 | 86.42 | 805.75 |
| NCP 2 over TCP byte-stream (Python → Python) | 44.62 | 66.17 | 80.08 | 890.58 |
| **NCP 2 over Zenoh (Python → Rust)** | **105.38** | **120.46** | **143.21** | **1,175.67** |
| **NCP 2 over Zenoh (Rust → Python)** | **83.96** | **93.96** | **114.58** | **1,092.58** |

### Added overhead over raw Zenoh + SHA-256 and over NCP 2 TCP

| Comparison | N = 0 | N = 127 | N = 1,788 | N = 87,381 (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| Rust: NCP 2 Zenoh / Raw Zenoh + SHA-256 | 1.24x (+12.5 µs) | 1.28x (+15.1 µs) | 1.21x (+16.2 µs) | 1.03x (+36.1 µs) |
| Rust: NCP 2 Zenoh / NCP 2 TCP | 2.43x (+38.4 µs) | 2.26x (+39.0 µs) | 1.80x (+41.5 µs) | 1.17x (+165.2 µs) |
| Python: NCP 2 Zenoh / Raw Zenoh + SHA-256 | 2.11x (+72.4 µs) | 2.35x (+92.5 µs) | 2.04x (+90.3 µs) | 1.10x (+80.5 µs) |
| Python: NCP 2 Zenoh / NCP 2 TCP | 3.08x (+92.9 µs) | 2.44x (+95.1 µs) | 2.21x (+96.6 µs) | 1.00x (−4.3 µs) |

At 1 MiB, Python's `hashlib` calls OpenSSL's hardware-accelerated ARMv8 SHA-256 while the Rust core crate uses pure-Rust `sha2` without assembly features, making the Python-to-Python 1 MiB SHA-256 arm slightly faster than the Rust-to-Rust 1 MiB arm.

## Reproduce

```sh
python3 -s benchmarks/zenoh-benchmark/run.py benchmarks/zenoh-benchmark/results --python PYTHON
python3 -s benchmarks/zenoh-benchmark/analyze.py benchmarks/zenoh-benchmark/results
```
