# Comparison benchmark: results of protocol 6

Protocol SHA-256 `d23c2566aa2367b513382a9bbcdeb2413c6fe9b6a58f1bb44ad30a055b0a12b8`; 420 runs in 3 blocks, 2026-12-15T04:01:58.656237Z to 2026-12-15T04:15:11.930058Z UTC; failed runs that counted: 0.
One-minute load average before the runs: 2.48 to 5.66. Power source: AC Power.
Disturbed attempts: 0; runs still disturbed after the last attempt: 0. Clock of a core before each run: 4.19 to 4.496 GHz; after it: 4.143 to 4.498 GHz. Waiting for the conditions: 1 minute in all.

Statistic: the median of three block medians, in µs. Range: the smallest and largest block median.

## Rust client and server

| Arm | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| NCP 2, pipe | 9.7 (9.6–9.8) | 14.9 (14.8–14.9) | 33.0 (33.0–33.2) | 912.5 (903.9–932.4) |
| NCP 2, pipe, no digest check | 9.6 (9.5–9.6) | 14.0 (14.0–14.1) | 24.5 (24.4–24.5) | 543.0 (541.9–552.0) |
| NCP 2, Unix socket | 10.2 (10.2–10.6) | 15.5 (15.4–15.8) | 33.6 (33.3–33.7) | 823.1 (804.2–831.5) |
| NCP 2, TCP | 25.2 (18.0–25.4) | 30.8 (30.8–31.1) | 51.5 (51.4–51.5) | 963.8 (961.2–968.4) |
| NCP 1.0.1, pipe | 37.2 (37.1–38.6) | 71.4 (71.0–71.7) | 434.9 (431.6–436.1) | not measured |
| gRPC (tonic), TCP | 47.6 (46.5–48.5) | 47.0 (46.3–48.8) | 54.2 (53.6–54.8) | 235.0 (231.0–242.3) |
| Zenoh, TCP | 57.4 (57.3–57.9) | 58.5 (57.8–59.5) | 63.0 (62.7–63.0) | 365.3 (364.5–367.3) |
| Raw pipe, no protocol | 4.6 (4.5–4.7) | 7.6 (7.5–7.6) | 8.4 (8.4–8.5) | 150.8 (150.7–151.7) |

## Python client and server

| Arm | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| NCP 2, pipe | 34.5 (24.4–40.4) | 58.5 (56.5–63.1) | 76.3 (72.1–78.2) | 865.6 (851.2–880.0) |
| NCP 2, pipe, no digest check | 38.8 (22.8–39.1) | 61.9 (61.7–62.4) | 62.9 (62.5–68.2) | 536.9 (528.6–537.9) |
| NCP 2, Unix socket | 34.9 (34.5–35.0) | 61.0 (57.2–65.8) | 75.4 (70.5–76.9) | 763.2 (743.4–768.2) |
| NCP 2, TCP | 47.8 (46.5–48.5) | 67.2 (65.5–67.5) | 84.4 (80.6–86.0) | 898.6 (888.5–908.1) |
| NCP 1.0.1, pipe | 473.6 (471.3–485.3) | 1265.0 (1264.6–1285.0) | 11615.3 (11544.5–11641.5) | not measured |
| gRPC (grpcio), Unix socket | 113.9 (111.8–116.5) | 116.2 (115.7–117.5) | 167.0 (166.4–176.1) | 3640.9 (3512.2–3656.5) |
| gRPC (grpcio), TCP | 124.9 (124.6–126.2) | 125.8 (122.2–127.3) | 130.3 (127.3–132.8) | 242.7 (242.1–252.3) |
| ZeroMQ, ipc | 56.4 (56.3–56.7) | 57.1 (56.8–57.7) | 79.7 (79.5–80.7) | 1057.1 (996.0–1087.9) |
| ZeroMQ, TCP | 63.0 (62.5–64.0) | 65.8 (63.8–66.0) | 87.9 (87.5–88.1) | 181.9 (178.7–182.0) |
| HTTP/1.1, TCP | 76.8 (76.5–77.3) | 78.1 (76.0–78.1) | 77.6 (74.5–78.3) | 150.0 (144.1–154.5) |
| Zenoh, TCP | 62.9 (61.3–63.6) | 64.2 (63.0–64.5) | 66.4 (64.2–66.4) | 153.5 (136.7–159.9) |
| Raw pipe, no protocol | 9.0 (8.3–9.3) | 9.0 (8.7–10.0) | 10.8 (9.5–10.8) | 187.0 (185.4–192.3) |

## Rust: arms of protocol 2

| Arm | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| gRPC (tonic), Unix socket | 35.1 (35.0–35.2) | 34.5 (27.6–34.7) | 57.2 (53.5–57.2) | 1199.5 (1198.9–1211.6) |
| gRPC (tonic), Unix socket + SHA-256 | 32.0 (31.9–35.9) | 34.7 (34.6–34.8) | 72.9 (72.6–73.1) | 1913.4 (1890.3–1946.0) |
| gRPC (tonic), TCP + SHA-256 | 47.7 (46.1–48.4) | 49.2 (49.1–49.5) | 74.4 (73.7–74.9) | 1137.5 (1119.0–1137.9) |
| Zenoh, TCP + SHA-256 | 58.0 (57.9–60.0) | 61.2 (59.6–61.2) | 82.2 (82.0–82.8) | 1109.5 (1109.1–1120.9) |
| Raw pipe + SHA-256 | 5.1 (5.0–5.2) | 8.8 (8.2–9.0) | 23.4 (23.3–23.4) | 882.5 (877.5–893.2) |

## Python: arms of protocol 2

| Arm | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| gRPC (grpcio), Unix socket + SHA-256 | 119.5 (114.5–120.9) | 118.4 (118.1–119.4) | 189.8 (183.2–193.6) | 4307.3 (4199.2–4352.8) |
| gRPC (grpcio), TCP + SHA-256 | 127.9 (127.5–131.7) | 132.9 (126.8–136.6) | 150.1 (149.3–152.0) | 972.2 (964.7–999.7) |
| ZeroMQ, ipc + SHA-256 | 59.4 (58.8–59.5) | 61.0 (60.9–61.2) | 99.7 (98.7–100.3) | 1700.7 (1687.7–1703.9) |
| ZeroMQ, TCP + SHA-256 | 67.5 (66.5–68.0) | 67.8 (67.0–70.0) | 107.9 (107.6–109.0) | 929.2 (916.3–932.9) |
| HTTP/1.1, TCP + SHA-256 | 79.2 (78.5–79.3) | 80.7 (80.5–84.5) | 93.0 (90.0–93.3) | 826.5 (826.3–834.0) |
| Zenoh, TCP + SHA-256 | 63.6 (62.0–64.6) | 67.7 (67.4–68.8) | 87.0 (85.1–87.1) | 811.0 (807.9–816.6) |
| Raw pipe + SHA-256 | 11.3 (9.1–11.7) | 10.4 (9.8–13.0) | 25.5 (25.4–25.7) | 812.6 (810.4–825.3) |

## Mixed languages over pipes

| Client, owner | N | NCP 2 | NCP 1.0.1 | Ratio |
| --- | ---: | ---: | ---: | ---: |
| Rust, Rust | 0 | 9.7 | 37.2 | 3.84 |
| Rust, Rust | 127 | 14.9 | 71.4 | 4.8 |
| Rust, Rust | 1788 | 33.0 | 434.9 | 13.2 |
| Rust, Python | 0 | 19.9 | 214.5 | 10.8 |
| Rust, Python | 127 | 26.7 | 685.4 | 25.7 |
| Rust, Python | 1788 | 43.0 | 6528.3 | 152 |
| Python, Rust | 0 | 19.6 | 248.3 | 12.7 |
| Python, Rust | 127 | 29.4 | 636.2 | 21.7 |
| Python, Rust | 1788 | 45.1 | 5431.1 | 120 |
| Python, Python | 0 | 34.5 | 473.6 | 13.7 |
| Python, Python | 127 | 58.5 | 1265.0 | 21.6 |
| Python, Python | 1788 | 76.3 | 11615.3 | 152 |

## Hypotheses

| # | Supported | Detail |
| --- | --- | --- |
| H1 | yes | 12 of 12 comparisons hold |
| H2 | yes | ncp2-rust-rust-pipe-n0: 9.7 µs (limit 15); ncp2-python-python-pipe-n0: 34.5 µs (limit 150); ncp2-python-python-pipe-n127: 58.5 µs (limit 150) |
| H3 | yes | 5.1 µs added (limit 10) |
| H4 | yes | 10 of 10 comparisons hold |
| H5 | no | 8 of 9 comparisons hold; ncp2-python-python-pipe-n1788 not below http-python-tcp-n1788 |
| R1 | no | 4 of H1 to H5 hold again: H1, H2, H3, H4 |
| R2 | yes | 9 of 9 comparisons hold |
| R3 | yes | 6 of 6 comparisons hold |

## Where the time of an NCP 2 call goes, over pipes

| Language | N | Floor | Rest of NCP 2 | Digest comparison | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rust | 0 | 4.6 | 5.0 | 0.1† | 9.7 |
| Rust | 127 | 7.6 | 6.4 | 0.9 | 14.9 |
| Rust | 1788 | 8.4 | 16.0 | 8.5 | 33.0 |
| Rust | 87381 | 150.8 | 392.1 | 369.5 | 912.5 |
| Python | 0 | 9.0 | 29.8 | 0.0† (below zero: digest, drawn as zero) | 34.5 |
| Python | 127 | 9.0 | 52.9 | 0.0† (below zero: digest, drawn as zero) | 58.5 |
| Python | 1788 | 10.8 | 52.1 | 13.4 | 76.3 |
| Python | 87381 | 187.0 | 349.9 | 328.7 | 865.6 |

† Smaller than the spread of the block medians of the two arms that give the part: variation between runs, not a measured cost.

## The integrity check alone, over pipes (exploratory)

Check: the raw pipe with SHA-256 at both ends minus the raw pipe. Rest of NCP 2: NCP 2 minus the raw pipe with SHA-256; below zero when NCP 2 is faster than the raw pipe with the same check.

| Language | N | Raw pipe | Check | Rest of NCP 2 | NCP 2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rust | 0 | 4.6 | 0.5 | 4.6 | 9.7 |
| Rust | 127 | 7.6 | 1.2 | 6.0 | 14.9 |
| Rust | 1788 | 8.4 | 15.0 | 9.6 | 33.0 |
| Rust | 87381 | 150.8 | 731.6 | 30.0 | 912.5 |
| Python | 0 | 9.0 | 2.4 | 23.1 | 34.5 |
| Python | 127 | 9.0 | 1.3 | 48.1 | 58.5 |
| Python | 1788 | 10.8 | 14.7 | 50.8 | 76.3 |
| Python | 87381 | 187.0 | 625.6 | 53.0 | 865.6 |
