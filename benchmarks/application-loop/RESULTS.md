# One Engram service or two, driving one CREBAIN world or two

**The scheduled and serial replies matched in all eight comparisons.** A different result matters just as much: in four further runs both worlds sent a successful second reply, but the host received only one. It stopped rather than repeat the uncertain operation.

[Run the original test](README.md) with access to the application sources, or check the [94 recordings](recordings.zip) without either simulator:

```sh
python3 -IBS benchmarks/application-loop/verify.py
python3 -OIBS benchmarks/application-loop/verify.py
```

## What happened in one step

In the two-kernel, two-world run on NEST 3.10.0 the first world reported a velocity of 1 m/s along x. The two drive populations reported 15 and 12 spikes. The local plan orders kernel 1 before kernel 0, with a brake row after each drive row. The two drive rows therefore have weights 1 and 3. The requested x acceleration was `(15 + 3 × 12)/100 − 1 = −0.49` m/s². Both brake counts were 2. The y acceleration was `(2 × 2 + 4 × 2)/100 = 0.12` m/s². This is a synthetic test rule, not a flight controller.

The host combined the **same** two source responses separately for both worlds. Each world received one action with its own previous state digest. The next neural input used both new velocities. The first observation was complete through 19 ms, not 20 ms. Eight steps ended at 160 ms with observations complete through 159 ms. The check did not advance a ninth step to try to fill that gap.

## Counts per NEST installation

Each row was executed once with NEST 3.10.0 and once with 3.11.0. A recorded exchange is one request and its response, including setup and closure. It is not an independent experiment. A dash means the two-world loss test did not apply.

| Kernels → worlds | Serial exchanges | Scheduled exchanges | With a hidden reply | Recordings across these runs |
| --- | ---: | ---: | ---: | ---: |
| 1 → 1 | 34 | 34 | — | 6 |
| 1 → 2 | 56 | 56 | 22 | 15 |
| 2 → 1 | 46 | 46 | — | 8 |
| 2 → 2 | 68 | 68 | 27 | 18 |
| **Per build** | **204** | **204** | **49** | **47** |

The two builds produced 914 recorded exchanges in 20 runs. The two-world cases hid the reply from world 1 at tick 2 **between the recorder and the client**. The successful reply is in the file. The live check matched its request identity to the timeout, checked the partial host state, and tried both tick 2 and tick 3. The scheduler refused both. Neither a new step nor a `finish` request appears in those prefixes. The files alone cannot establish how the client classified the loss or whether it tried another local admission.

## What was checked

- [SDK `52716db`](https://github.com/sepahead/NCP/commit/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0), [CREBAIN `89ef72f`](https://github.com/sepahead/crebain/commit/89ef72fe93ef155a39794dee6f580e0a23848308), Engram `836a6239`. Both applications selected this SDK without a dependency override. Each opening named the expected application, contract and Python `2.0.0rc8` or Rust `2.0.0-rc.8` implementation. These are observations at the source, build and session boundaries, not remote attestation.
- Apple M4 Max, macOS 26.5.1 arm64, Rust and Cargo 1.91.1, release body. Python 3.11.15 with NEST 3.10.0 used Engram contract 1.0.0. Python 3.11.13 with NEST 3.11.0 used contract 1.1.0. The [live check](check.py) required a fresh serial reference per build and layout. It did not assume that versions were interchangeable.
- The [offline reader](verify.py) was written after the runs. It rechecks the full file and call roster, responses, source identities, the neural windows, feedback currents, weights, state links and body requests using NCP alone. It also compares the recorded loss prefixes with the corresponding serial results. Both Python 3.11 and 3.14 passed in ordinary and optimized modes. Opening controls reject the wrong run, application, contract and SDK.
- The comparison uses the same model implementations in both orders. It checks integration, not independent model correctness, throughput or the relative speed of protocols. The full application service launcher and the simulated drone's physics need their own tests. No device was connected.

## File identities

| Input or output | SHA-256 |
| --- | --- |
| [Plan](README.md) | `7b46ef1cb37a40442c8e2a633212ff0e1fbda2cbafe7a54ab5448657e77e3c84` |
| [Live runner](check.py) | `e684c246023d728f38ad0f6f23667886b95bf5330af84d0f2923a740fa24950a` |
| [Topology example](../../python/examples/topology_lab.py) | `bb09cba4e437319d83ea821b89c3a5e06144aeda2f21157fd132d8b4755b38a2` |
| Body executable used for both builds | `2b53009635b1de01c4d088abdbd8fd10c260c35f5c662f3c3e0d9dd29a53645b` |
| [Recordings](recordings.zip) | `1b5c2983beaf430086acd765632dc1fffdfcf13c4ba0059762fec2733ac4328d` |
