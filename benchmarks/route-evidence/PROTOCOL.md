# Which wrist command survived an export error?

Protocol R1, 27 December 2026. This plan precedes the new calculations and the extended simulator runs. The four-tick example, its gains, and the earlier MUSIC discrepancies were already known. The proposed code, proof and counterexample are design work, not results of a blind search.

## Decision and scope

An analyst compares a run of two simulated neural kernels driving two worlds. The drive network sends one neuron to both worlds. A dashboard keeps selected columns rather than all spike trains. If **one export group** can contain stale values and its location is not known, what is the smallest extra field, computed only from the requested command, that guarantees recovery of the exact east wrist request?

This is a question about an **offline export after verification**. Require the same trusted plan, role, run and tick, complete windows, the intended response identity and a successful replay before projection. These are not part of the uncertain values. Reject invalid inputs. The answer is not an NCP receipt. It never changes an execution verdict, permits a retry, certifies an applied acceleration or authorizes motion. Retain original evidence. Do not infer that current components have independent failures or that any such fault occurred.

## Frozen inputs

| Input | Commit |
| --- | --- |
| [NCP SDK](https://github.com/sepahead/NCP/tree/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0) | `52716db0f7448b1caf7ddc1bb9ddd788d34f69a0` |
| [CREBAIN example and reducer](https://github.com/sepahead/crebain/tree/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-routes) | `89ef72fe93ef155a39794dee6f580e0a23848308` |
| [pid-rs recovery criterion](https://github.com/sepahead/pid-rs/blob/ffb2168bca9fc6683349d9621639403dee51800f/reading/decisions.md#when-can-the-target-survive-a-false-reading) and `pid-core` | `ffb2168bca9fc6683349d9621639403dee51800f` |

Use `examples/many-to-many.json` (SHA-256 `5d356990456a05b81ec61397e178a31018b8f9cbf4ffe8bbc0603a00150dbfff`). Use its route order and the actual implementation `exchange.py` (SHA-256 `a6c9fbfc2f04b559c00fadc4ff58deae1124b1db0a6b786ad064deef96c8e8ee`). Vary only the step count and specified current inputs. A change to the plan, gains, clipping order, units, tick, channel identity or fault groups needs a new qualification.

## Projection

For one completed observation window let `x, y` be the counts of drive neurons 0 and 1. Let `z` be the total brake count. The example adds `−1000z`, `−100x`, `+1000y` in this order, clipping to ±5000 after **each** addition. The values are in thousandths of a metre per second squared. Record integer labels:

```
u = min(50, x + 10z)
v = min(10, y)
q = min(100, 50 − u + 10v)
requested wrist acceleration = (q − 50) / 10 m/s²
```

Check this identity against the ordered reducer, not a sum clipped only at the end. Let `w` be the independently read west input for the same drive neuron, with the same count cap as `v`. Let `c = f(q)` be the extra field, read from the tick journal's intent, not from the other four exported values. Use the east reducer input for `u, v`, the west reducer for `w` and the east body request for `q`. Cross-check the values against the source transcripts. In a clean row `v = w`.

## Fault groups and proposed code

An export can replace any subset of the values in **one** row below by any in-range values, including the originals. The group is unknown. No propagation to live traffic is modelled.

| Group | Fields that may be stale | Example |
| --- | --- | --- |
| A | `u, v` | A stale east reducer export |
| B | `v, w` | A shared drive-neuron column reused in both branches |
| C | `q` | A stale world-request column |
| D | `c` | A stale journal column |

A and B overlap. Do not count their three fields as three independent fault sites. Use the [pid-rs intersection test](https://github.com/sepahead/pid-rs/tree/ffb2168bca9fc6683349d9621639403dee51800f/audit/research/fault-tolerant-shared-exclusions) on the complements of these groups. Include each group paired with itself. If the location were known, any surviving group alone would determine `q` even without `c`. For a hidden location the only nontrivial intersections are `(u,c)` and `(w,c)`. Test the latter with `w=v` on clean rows.

Compare `0` (no added information), the command sign (three symbols), `q mod 51`, `q mod 64` (ordinary low six bits), a cap-aware label `q mod 51` for `q < 100` and `51` for `q = 100`, and a full copy `q` (101 symbols). The proposed 52-symbol alphabet uses six bits in a packed record. The cost is the **added field only**, with the west count already available. Seven bits for the full copy are a strong simple alternative. One byte per field gives no byte saving. Do not claim wire compression or lower NCP latency.

Predeclared adverse example: `u = 14` and `v = 0` or `7` give `q = 36` or `100`. They share their low six bits. A stale world request in the first case and a stale drive export in the second can give the same row. The cap-aware rule must distinguish them. Check a lower bound using the 51 commands at `v = 0` and the capped command at `v = 10` for every fixed `u`. Recheck the case with no west copy: A versus C leaves only `c`. Also extend the model to allow both reducers' three fields to be stale together. A code qualified for the smaller family must not be assumed adequate there.

## Verification and comparators

1. Use the complete abstract support `0 ≤ u ≤ 50, 0 ≤ v ≤ 10`, with integer coordinates. All 561 pairs follow from some count inputs (`x=u, y=v, z=0`); they need not all be physiologically attainable. Verify the actual reducer on this grid and on clipping controls. Prove the reduction and the recovery condition for the stated model. Check the alphabet lower bound and the proposed upper bound in Lean. Distinguish the proof from simulator and SDK tests.
2. For each code, check every pair of surviving groups by equality of projections, then independently check clean row pairs against the allowed changes. Enumerate every replacement on the finite alphabets, including unchanged values. An unambiguous report must give the true `q`. Ambiguity must be reported, never broken by guessing. Count generated replacements by clean row and group, not as independent samples. Compare with a decoder that knows the faulty group, testing at most one changed field, allowing two arbitrary changed fields, and direct retained command data. Reject malformed, absent and incompatible controls.
3. Apply the published shared-exclusion definition on the clean groups, then use the project's intersection reduction. Compute actual categorical values with Rust `pid-core` on the same 561 equally weighted rows. Check a clean representation `q` versus `(u,v)` and the two critical joint labels `(u,c)` versus `(w,c)` with target `q`. Compare the returned shared net value in nats to the direct logarithm of the matching counts to absolute tolerance `1e-10`. Report the gap to target entropy. The second calculation tests **the same zero-gap decision** as the intersection family; do not equate its numerical value to a larger family's. Integer support determines the certificate, never a floating tolerance or an empirical fit. A direct finite-set test needs no PID library.
4. Run both PyNEST 3.10.0 and 3.11.0 via CREBAIN. Use 64 steps of 20 ms, two workers, all existing feedback and one owner per mutable kernel. Preserve the 1 ms unread tail. In order, set drive 0, drive 1, brake 0, brake 1 and trim currents (pA) to `(0,1200,900,600,1100)`, `(2000,0,0,0,0)`, `(0,2000,0,0,2000)`, `(2000,0,2000,2000,1200)`, `(1200,1600,0,900,600)`. Add five input sets: for seeds 20261228 through 20261232 inclusive, draw five `randrange(0,2001,100)` values from a new Python `random.Random(seed)` per set. These seeds choose **inputs**, not NEST randomness. Require live and serial replay equality for every transcript and valid receipts before analysis. Keep per-run counts of observed labels, saturation and compatibility. Never infer a fault rate from injected replacements. The two builds and the 64 ticks within a run are not independent trials.
5. For cost comparisons, use a release build and five fresh process blocks on the fixed clean table. Measure the direct projection test and independent pair comparison separately from Rust categorical computation. Include a no-extra-field and full-copy baseline. State the clock, actual repetitions, means, sample standard deviations and ranges. This offline work is not in a request path. Do not time it during other measurements or builds.
6. Preserve errors. Stop on a mismatched integer classification, a wrong or missing expected output, malformed capture, export identity mismatch, divergent reader or incomplete run. Keep failure logs and rerun corrected work under a new directory. Run Python readers in ordinary and optimized mode. Save source identities, commands and output digests. Separate all new results from historical campaigns and from direct claims about hardware.
