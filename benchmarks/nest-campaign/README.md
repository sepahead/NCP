# NEST campaign

This campaign measures the cost of coupling NEST 3.10.0 to a peer process with NCP 1.0.x, NCP 2, and MUSIC 1.2.1 across three networks, four network sizes, one to eight NEST threads, 1/5/20 ms intervals, and two payloads. It also verifies whether each coupling delivers exact spikes and membrane potentials.
All runs used the NEST 3.10.0 build (recorded in Git history under `benchmarks/nest-coupling`) with Open MPI 5.0.10 and MUSIC 1.2.1 on an Apple MacBook Pro (Mac16,5, M4 Max, macOS 26.5.1).

Eight timing protocols and five exact-content protocols were fixed before their runs:

| Protocol | Question | Runs | Status |
| --- | --- | --- | --- |
| [`PROTOCOL.md`](PROTOCOL.md) (run 1) | Cost of the coupling with NCP 1.0.x and MUSIC | 573, of which 9 failed closed | Superseded: the readback dominated the cost (see below) |
| [`PROTOCOL-2.md`](PROTOCOL-2.md) | The same, with a readback of constant cost | 558 | The timing results for NCP 1.0.x and MUSIC |
| [`PROTOCOL-CONTENT.md`](PROTOCOL-CONTENT.md) | Exact delivery of every spike | 72 trials | The content results |
| [`PROTOCOL-3.md`](PROTOCOL-3.md) | Cost of the coupling with NCP 2, against NCP 1.0.1 and MUSIC | 774 in run 1 | Content valid; timing disturbed (see below) |
| [`PROTOCOL-4.md`](PROTOCOL-4.md) | Protocol 3 under controlled conditions, with the time of every step | 43 attempts, then stopped | A pilot: its clock check at the end of a run marked normal readings as disturbed (see below) |
| [`PROTOCOL-5.md`](PROTOCOL-5.md) | Protocol 4 with a clock limit of 3.8 GHz at the end of a run (pre-rev-3 SDKs) | 774 | Pre-rev-3 timing results for NCP 2 against NCP 1.0.1 and MUSIC |
| [`PROTOCOL-6.md`](PROTOCOL-6.md) | Protocol 5 repeated on the December 2026 hardened and optimized rev-7 SDKs (`93fa84a`) | 774 (0 disturbed) | Current December 2026 timing results for NCP 2 against NCP 1.0.1 and MUSIC |
| [`PROTOCOL-CONTENT-2.md`](PROTOCOL-CONTENT-2.md) to [`PROTOCOL-CONTENT-5.md`](PROTOCOL-CONTENT-5.md) | Whole-run spike and voltage comparisons on up to eight networks | 96 to 216 trials | [Whole-run analysis](results-content-5/analysis.json) |
| [`PROTOCOL-CONTENT-6.md`](PROTOCOL-CONTENT-6.md) | Compare each reply with a direct read and each complete run with one uninterrupted simulation | 576 trials, eight seeds per setting | [Every reply and the separate Rust recount](step-replay/README.md) |

[`summary.md`](summary.md) holds the tables of protocols 1, 2, and the content part (`summary.py` writes it from the analysis files). [`results-3/summary.md`](results-3/summary.md) holds protocol 3, [`results-5/summary.md`](results-5/summary.md) holds protocol 5, and [`results-6/summary.md`](results-6/summary.md) holds protocol 6.

## Can an agent use the right measurement at the right step?

At `4dc4746` both clients matched all 691,200 replies in [content protocol 6](step-replay/README.md).
We compared each reply with direct NEST in steps, then checked the same complete records
against uninterrupted NEST. A mismatch in one reply fails even if the global count agrees.
There were 6,766 quiet replies. Omitting one would change the agent's observation history.
See the [72 settings](step-replay/results/settings.csv) for means and variability over eight seeds.

## In short (protocol 6 and content protocol 5, December 2026 SDKs)

In [protocol 6](PROTOCOL-6.md) (16 December 2026, clean commit `93fa84a`, 774 of 774 runs, **0 disturbed attempts**, reference drift `0.999–1.006`), an NCP 2 exchange added **23.3 to 34.0 µs** to each 1 ms step of the Brunel network with a Rust host, and **46.9 to 66.5 µs** with a Python host (at 1,000 neurons: **23.3–24.7 µs** Rust and **46.9–54.0 µs** Python).
NCP 1.0.1 added **216.2 to 245.0 µs** (Rust) and **487.1 to 521.3 µs** (Python), **7 to 10.5 times** as much.
A round trip to an echo process without a protocol took **7.5 to 11.2 µs**.
When each step returned its full spikes (part D4), NCP 2 added **39.1 to 130.7 µs** with a Rust host and **70.8 to 170.7 µs** with a Python host, whereas NCP 1.0.1 added **433.0 to 1,357.3 µs** (Rust) and **853.6 to 2,487.3 µs** (Python) and could not carry 10,000 neurons at 5 ms because of its 64 KiB frame limit.
G1, G2 (0.030 ms), G4, G5, G6 and G7 met their criteria. **G3 failed.** At 10,000 neurons and 5 ms the median excess wall time per exchange was 264.010 µs. The direct median time outside owner work was 130.730 µs (G7). Each limit was 150 µs. [Different questions and calculations](../../docs/NCP-2-EVIDENCE.md)

At `c07127c` each of two hosts matched 33,082,902 reference spikes and 86,356,800 voltage samples in 216 trials. In 5,071,542 reference spikes the offset bits differed from positive zero. The test compared whole runs with multiplicities. It did not check which reply carried each event.
In this installation MUSIC delivered exact recorded spikes only with one NEST thread.
The [19 December study with eight seeds](music-threads/README.md) adds an event archive
and a figure. In its 1,000-cell network the receiver got repeated copies of one train
in each group of adjacent channels. Those timings cannot compare equal work.

<a href="results-6/figures/overhead_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-6/figures/overhead_dark.svg">
  <img src="results-6/figures/overhead_light.svg" alt="Protocol 6 (December 2026 SDKs): time added per 1 ms step of the Brunel network (1,000 and 10,000 neurons, 1, 4, and 8 threads): 7.5 to 11.2 us raw pipe, 23.3 to 34.0 us NCP 2 Rust, 46.9 to 66.5 us NCP 2 Python, 216.2 to 245.0 us NCP 1.0.1 Rust, 487.1 to 521.3 us NCP 1.0.1 Python.">
</picture>
</a>

<a href="results-6/figures/spikes_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-6/figures/spikes_dark.svg">
  <img src="results-6/figures/spikes_light.svg" alt="Protocol 6 (December 2026 SDKs): time added when each step returns its full spikes (Brunel on 4 threads): 39.1 to 130.7 us NCP 2 Rust, 70.8 to 170.7 us NCP 2 Python, versus 433.0 to 2,487.3 us NCP 1.0.1 (which fails at 10,000 neurons, 5 ms due to its 64 KiB frame limit).">
</picture>
</a>

## Measures

`chunked` runs NEST in intervals of Δ in one process and reads the spike count after each interval. An NCP arm runs the same workload through a host calling the NEST owner once per interval.
The NCP cost per exchange is O = (W(NCP arm) − W(`chunked`)) / (2000/Δ), where W is the wall time of a 2 s simulated run paired within a block.
The MUSIC cost per run is W(`music`) − W(`mono`), where `mono` simulates 2 s in one call.
Both metrics subtract wall times of separate processes, so noise grows when simulation work is long and exchanges are few (such as 10,000 neurons at Δ = 20 ms, 100 exchanges). Some medians are therefore negative.
Protocol 4 adds in-process timing for each step. Step overhead is host call time minus owner NEST work, or the raw round trip of `chunked-pipe` (sending to an echo process with no protocol).

## Results of protocol 2

All 558 runs were valid, and every arm recorded the same number of spikes in NEST's own recorder within each configuration and block. The recorder totals equal those of run 1 in all 558 runs (H6).

| # | Hypothesis | Holds |
| --- | --- | --- |
| H1 | At Δ = 1 ms, the Python SDK 1.0.1 costs less per exchange than 1.0.0, for each size and thread count. | yes |
| H2 | The median of the 18 median costs per exchange of the Python SDK 1.0.1 in part D1 is at most 0.6 ms. | yes: 0.52 ms |
| H3 | A Rust host costs less per exchange than a Python host in every configuration of D1. | no |
| H4 | With 25,000 neurons, the Python SDK's cost per exchange is at most twice that with 250 neurons. | yes: 0.57 and 0.50 ms |
| H5 | Every run is valid, and the recorded counts agree across arms. | yes |
| H6 | The recorder totals equal those of run 1. | yes |

- **Cost per exchange.** At Δ = 1 ms in D1, an exchange cost 0.48 to 0.56 ms with Python SDK 1.0.1, 1.39 to 1.59 ms with 1.0.0, and 0.19 to 0.25 ms with a Rust host and Python owner. H3 fails in two of 18 configurations (both at 10,000 neurons and Δ = 20 ms, 100 exchanges per run, where process noise dominates). In the other 16 configurations, the Rust host costs less.
- **Spikes in every step (D4).** Returning the spikes, as JSON numbers, cost 0.8 to 2.6 ms per exchange with the Python SDK. Brunel with 10,000 neurons at Δ = 5 ms is not in protocol 2: some steps had up to 8,112 spikes, more than the 65,536-byte frame of NCP 1.0.x can carry.
- **MUSIC.** MUSIC added 2.0 to 28.7 ms to a 2 s run of the 1000-neuron Brunel and alpha networks, much less than NCP 1.0.x, which makes a round trip between processes for each exchange. With the adaptive (`aeif`) network, it added about 1.1 s with one thread and 0.07 s with four. MUSIC runs inside one MPI job. The timing of MUSIC runs with more than one thread measures a coupling that does not deliver the correct spikes (next section). Part D4 has no `mono` arm, so it gives no MUSIC cost.

## Results of the content protocol

| NEST threads | Trials | NCP 1.0.1 exact | MUSIC exact | MUSIC channels with the exact spike train (of 1000) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 18 | 18 | 18 | 1000 |
| 2 | 18 | 18 | 0 | 500 |
| 4 | 18 | 18 | 0 | 250 |
| 8 | 18 | 18 | 0 | 125 |

NCP 1.0.1 delivered exactly the spikes of the reference in every trial, with every thread count.
MUSIC delivered exact recorded spikes with one NEST thread. With T threads, only n/T of the n channels carried their neuron's exact spike train, while NEST's own recorder stayed exact.
[`music-threads/`](music-threads) reproduces this with the per-neuron and the channel-list forms of the MUSIC connection.

## Results of content protocol 2

The 96 trials ran on 2 November 2026 from 15:15 to 15:51 UTC, from the clean commit `e7f18e1`. None failed.
Each trial compared every spike that a host received, its neuron and its time, with NEST's recorder in a separate run: 42,026,126 spikes in all, for the two hosts together.
Timing was not measured, so the trials did not need protocol-5 clock conditions. Other programs ran concurrently, and the laptop ran on battery for part of the time.

| Neurons | NEST threads | Trials | NCP 2 Python host exact | NCP 2 Rust host exact | Spikes per trial |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1000 | 1 | 18 | 18 | 18 | 18,217 to 116,892 |
| 1000 | 2 | 18 | 18 | 18 | 18,165 to 116,962 |
| 1000 | 4 | 18 | 18 | 18 | 18,167 to 116,858 |
| 1000 | 8 | 18 | 18 | 18 | 18,173 to 116,878 |
| 10,000 | 1 | 6 | 6 | 6 | 713,096 to 716,538 |
| 10,000 | 2 | 6 | 6 | 6 | 713,746 to 716,976 |
| 10,000 | 4 | 6 | 6 | 6 | 712,176 to 716,893 |
| 10,000 | 8 | 6 | 6 | 6 | 712,786 to 715,696 |

| # | Hypothesis | Holds |
| --- | --- | --- |
| K1 | In every trial, the NCP 2 Python host receives exactly the reference multiset. | yes |
| K2 | In every trial, the NCP 2 Rust host receives exactly the reference multiset. | yes |
| K3 | For the 24 configurations of the content protocol, the reference total of each trial equals that of the same configuration and block in the content protocol. | yes: 72 of 72 |

This also checks the readback of protocols 2 to 5, which reads the recorder's ASCII files after each interval: it gave exactly NEST's spikes in every trial.
The records are in [`results-content-2/`](results-content-2).

## Results of content protocol 3

[`PROTOCOL-CONTENT-3.md`](PROTOCOL-CONTENT-3.md) was fixed on 18 November 2026 (SHA-256 in [`PROTOCOL-CONTENT-3.sha256`](PROTOCOL-CONTENT-3.sha256)) and pushed in commit `45c8581` before its trials.
It checks whether revision 7 delivers exactly what NEST simulated: every spike (neuron, step, and float64 off-grid offset for precise-timing neurons) and every membrane-potential sample of 20 neurons at each 0.1 ms step, bit for bit.
It adds five NEST models to the three base networks: Hodgkin-Huxley, Izhikevich, generalized integrate-and-fire with escape noise, precise-timing integrate-and-fire, and Brunel with STDP. The new harness lives in [`harness/networks7.py`](harness/networks7.py), [`harness/ncp2_owner7.py`](harness/ncp2_owner7.py), [`harness/ncp2_host7.py`](harness/ncp2_host7.py), [`harness/ncp2-rust7`](harness/ncp2-rust7), and [`harness/content3.py`](harness/content3.py). The owner simulates each interval with `nest.Simulate`, sends six typed arrays, and clears NEST's memory devices.

The 216 trials ran on 18 November 2026 from 17:58 to 18:59 UTC, from the clean commit `45c8581`, while other programs kept the one-minute load average between 3.6 and 19.5. None failed.
The self-test of the comparison detected each of its nine kinds of difference before the first trial.
Both hosts received exactly the reference in every trial: 66,165,804 spikes and 172,713,600 samples of the membrane potential, counted over both hosts, with every float64 equal bit for bit.

| Network | Trials | Exact in both hosts | Spikes per trial | Spikes off the grid |
| --- | ---: | ---: | ---: | ---: |
| `alpha` (iaf_psc_alpha) | 24 | 24 | 25,370 to 26,262 | 0 |
| `brunel` (iaf_psc_delta) | 24 | 24 | 116,551 to 116,962 | 0 |
| `aeif` (aeif_cond_exp) | 24 | 24 | 18,165 to 18,278 | 0 |
| `hh` (hh_psc_alpha) | 24 | 24 | 8,038 to 9,600 | 0 |
| `izhikevich` | 24 | 24 | 50,055 to 50,283 | 0 |
| `gif` (gif_psc_exp, escape noise) | 24 | 24 | 102,310 to 102,797 | 0 |
| `precise` (iaf_psc_exp_ps) | 24 | 24 | 211,033 to 211,636 | 5,071,542 |
| `brunel_stdp` (iaf_psc_delta, stdp_synapse) | 24 | 24 | 129,737 to 130,699 | 0 |
| `brunel`, 10,000 neurons | 24 | 24 | 712,176 to 716,976 | 0 |

Each trial also compared 399,800 samples of the membrane potential in each host.

| # | Hypothesis | Holds |
| --- | --- | --- |
| K1 | In every trial, the NCP 2 Python host receives exactly the reference multiset of spikes, offsets bit for bit. | yes |
| K2 | In every trial, the NCP 2 Rust host receives exactly the reference multiset of spikes, offsets bit for bit. | yes |
| V1 | In every trial, the NCP 2 Python host receives exactly the reference multiset of membrane potential samples, bit for bit. | yes |
| V2 | In every trial, the NCP 2 Rust host receives exactly the reference multiset of membrane potential samples, bit for bit. | yes |
| S1 | In every trial, each owner sent what its host received, and each owner exited with status 0. | yes |
| K3 | For each of the 32 configurations of content protocol 2 and each block, the reference spike total equals that of content protocol 2. | yes: 96 of 96 |

The records are in [`results-content-3/`](results-content-3), and `analyze_content3.py` writes the analysis.

## Results of content protocol 4

[`PROTOCOL-CONTENT-4.md`](PROTOCOL-CONTENT-4.md) repeats content protocol 3 with the speed changes of both SDKs (commit `9df6b71`), which change no rule and no verdict. It was fixed and pushed in commit `7a9d7a9` before its trials (SHA-256 in [`PROTOCOL-CONTENT-4.sha256`](PROTOCOL-CONTENT-4.sha256)).

The 216 trials ran on 19 November 2026 from 02:02 to 03:02 UTC, from the clean commit `47a61a4`. Other programs on the computer made the one-minute load average 2.4 to 45.4 before a trial. None failed.
**Both hosts received exactly the reference in every trial, and every hypothesis holds**: 66,165,804 spikes and 172,713,600 samples of the membrane potential, counted over both hosts, with every float64 equal bit for bit. These totals equal those of content protocol 3, as NEST gives the same events for the same seed.
For each configuration of content protocol 2, the reference spike total of each block equals that of protocol 2 (K3, 96 of 96). [`results-content-4/`](results-content-4/analysis.json) holds every trial and the analysis.

## Results of content protocol 5

[`PROTOCOL-CONTENT-5.md`](PROTOCOL-CONTENT-5.md) repeats content protocol 3 on the December 2026 hardened and optimized SDKs (commit `c07127c`, SHA-256 in [`PROTOCOL-CONTENT-5.sha256`](PROTOCOL-CONTENT-5.sha256)).

The 216 trials ran on 15 December 2026 on the clean commit `c07127c` (`worktree_clean = true`), across all eight NEST networks and seven neuron models (`aeif`, `alpha`, `brunel` 1k and 10k, `brunel_stdp`, `gif`, `hh`, `izhikevich`, `precise`), 1–8 threads, and `delta_t = 1 ms` & `5 ms`. Zero trials failed.
At `c07127c` each of two hosts matched 33,082,902 reference spikes and 86,356,800 voltage samples in 216 trials. In 5,071,542 reference spikes the offset bits differed from positive zero. The test compared whole runs with multiplicities. It did not check which reply carried each event. Across the two hosts the comparisons therefore account for 66,165,804 spikes, including 10,143,084 offsets that differ from positive zero, and 172,713,600 voltage samples. Each of the six criteria (K1, K2, V1, V2, S1 and K3) held for its recorded observations. [Source](results-content-5/analysis.json)

<a href="../../docs/figures/ncp2/ncp2-nest-coupling-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../docs/figures/ncp2/ncp2-nest-coupling-dark.svg">
  <img src="../../docs/figures/ncp2/ncp2-nest-coupling-light.svg" alt="In 216 trials each host reproduced the complete recorder contents. Across six Brunel settings the median time per 1 ms step outside owner work ranged from 23.3 to 34.0 microseconds for Rust and 46.9 to 66.5 for Python." width="860">
</picture>
</a>

## Protocol 3, run 1

All 774 runs of 23 October 2026 (19:00 to 20:48 UTC) were valid. At every NCP host, received spike counts equaled NEST's recorder total, counts agreed across arms within each configuration and block (G4), and totals equaled protocol 2 (G5). NCP 2 carried Brunel with 10,000 neurons at Δ = 5 ms, which NCP 1.0.x refuses. Protocol 3 compares spike counts rather than individual spikes. [Content protocol 2](PROTOCOL-CONTENT-2.md) compares every spike and confirmed exact delivery.

The timing of the run is disturbed:

- The computer ran on battery for the first 30 minutes.
- During block 1, its lid closed for 7.5 minutes. The computer slept for 5 to 8 s per minute, and thermal pressure rose to level 4 several times.
- The one-minute load average before a run had a median of 6.6. Its six highest values (38 to 125) occurred between 19:34 and 19:36 UTC while the computer slept and woke, and their cause is not established.
- The reference became slower and stayed slower. `mono` of Brunel with 1000 neurons and 1 thread took 0.675 s in block 0 and in protocol 2, 0.934 s in block 2, and 0.877 s on 24 October. On 24 October the processor ran at about 3.1 GHz on one core and 2.9 GHz on all cores (an M4 Max performance core is rated at up to 4.5 GHz), with High Power selected and the power adapter connected.

The `chunked` reference took as long as in protocol 2 in block 0 (median ratio 1.00), and 26 % and 37 % longer in the medians of blocks 1 and 2, with single runs up to 14 times longer. Single block values of the cost per exchange therefore lie between −172 and +272 ms.

| # | Hypothesis | Holds |
| --- | --- | --- |
| G1 | At Δ = 1 ms in D1, NCP 2 costs less per exchange than NCP 1.0.1, for each host language, size, and thread count, in every block. | no; the timing is disturbed |
| G2 | The median of the six median costs per exchange of NCP 2 with the Rust host at Δ = 1 ms in D1 is at most 0.10 ms. | yes: 0.036 ms |
| G3 | Each D4 configuration of NCP 2 with the Rust host has a median cost per exchange of at most 0.15 ms. | no; the timing is disturbed |
| G4 | Every run is valid, and the recorded counts agree across arms. | yes |
| G5 | The recorder totals equal those of protocol 2. | yes |

The records stay in [`results-3/`](results-3) as they were written.

## Protocol 4

Protocol 4 repeats protocol 3 and adds the time of every step. Before each run, `run4.py` waits for the power adapter, nominal thermal pressure, a core at 4.0 GHz or more, and a load average below 8. It repeats a run during which the computer slept or the conditions failed. A block whose `chunked` reference drifts more than 10 % from protocol 2 leaves the timing hypotheses unadjudicated.
It could not run before 2 November 2026, because the processor stayed limited to about 3.1 GHz from 23 October until a restart.
Its smoke runs under that limit gave median overheads per exchange of 29 and 35 µs for NCP 2 Rust, against 13 and 14 µs for the raw round trip and 299 and 313 µs for NCP 1.0.1. [`profiling/`](profiling) explains why owner protocol code runs slower inside the NEST process than standalone. These smoke numbers are not campaign results.

Corrections to the background text of [`PROTOCOL-4.md`](PROTOCOL-4.md), found on 24 October 2026 before any run (protocol rules are unchanged):

- The text stated that other programs raised load average to 125. Those peaks fell while the computer slept and woke with its lid closed, and their cause is not established.
- The text stated that the processor ran at up to 4.5 GHz earlier. That is the chip rating, because no clock was measured before 24 October. The measured evidence is the slower `mono` reference.
- It says that the owner's protocol code runs two to four times slower inside the NEST process. Against the owner without NEST, the profile gives 1.6 times with a count and 2.3 to 3.2 times with spikes.

The gate's clock threshold of 4.0 GHz had not been observed at full speed when protocol 4 was fixed. After the restart of 2 November 2026, the probe read 4.009 to 4.491 GHz before the attempts of protocol 4, so no deviation was needed.

## Protocol 5

Protocol 4 started on 2 November 2026 at 00:13 UTC and was stopped at 00:19 UTC after 43 attempts of block 0.
11 attempts were marked as disturbed only because a core ran at 3.962 to 3.999 GHz just after a long run, below the limit of 4.0 GHz that protocol 4 set to detect the limit of about 3.1 GHz. Seven of them were attempts of the NCP 1.0.1 Rust host, so the check would have removed the slower arms' long runs more often than the others.
[Protocol 5](PROTOCOL-5.md) changes protocol 4 in one way: a run is disturbed when a core drops below 3.8 GHz at its end. Pre-run conditions stay unchanged. The 43 attempts stay in [`results-4-pilot/`](results-4-pilot) as a pilot record and are not results.

## Results of protocol 5

All 774 runs ran on 2 November 2026 from 00:22 to 02:20 UTC on their first attempt from clean commit `ac8fbf9`.
Before each run, the laptop used AC power at thermal pressure 0, a core ran at 4.000 to 4.508 GHz, and the one-minute load average was 1.69 to 7.96.
No run slept. The runner waited 44 minutes in total for those conditions.
At run end, a core ran at 3.873 to 4.508 GHz. Protocol 4 would have repeated the 164 runs (across all arms) that ended below 4.0 GHz.
In the medians of the three blocks, the `chunked` reference took 1.003 to 1.007 times as long as in protocol 2, so every block is admissible for timing.

| # | Hypothesis | Holds |
| --- | --- | --- |
| G1 | At Δ = 1 ms in D1, NCP 2 costs less per exchange than NCP 1.0.1, for each host language, size, and thread count, in every block. | no: 11 of 12 comparisons hold (see below) |
| G2 | The median of the six median costs per exchange of NCP 2 with the Rust host at Δ = 1 ms in D1 is at most 0.10 ms. | yes: 0.032 ms |
| G3 | Each D4 configuration of NCP 2 with the Rust host has a median cost per exchange of at most 0.15 ms. | no: 0.200 ms with 10,000 neurons at Δ = 5 ms (see below); 0.044 to 0.054 ms in the other three |
| G4 | Every run is valid, and the recorded counts agree across arms. | yes |
| G5 | The recorder totals equal those of protocols 2 and 3. | yes: 759 runs compared with protocol 2, and 774 with protocol 3 |
| G6 | At Δ = 1 ms in D1, the median overhead of NCP 2 is lower than that of NCP 1.0.1, for each host language, size, and thread count, in every block. | yes: 12 of 12 comparisons |
| G7 | Each D4 configuration of NCP 2 with the Rust host has a median overhead of at most 0.15 ms. | yes: 36 to 119 µs |

- **Overhead per exchange.** At Δ = 1 ms in D1, NCP 2 added 23 to 32 µs with the Rust host and 50 to 61 µs with the Python host (7.7 to 9.8x and 8.5 to 9.7x lower than NCP 1.0.1 at 228 to 248 µs and 492 to 524 µs). The raw round trip took 8 to 11 µs, so NCP 2 Rust added 15 to 21 µs above it. Overhead grew with longer intervals for every arm, including the raw round trip (at 10,000 neurons and Δ = 20 ms, 24 to 31 µs raw and 79 to 98 µs NCP 2 Rust). The campaign does not identify that cause.
- **Spikes in every step (D4).** NCP 2 sends step spikes as two binary arrays and added 36 to 119 µs with Rust and 68 to 160 µs with Python. NCP 1.0.1 sends JSON number lists, added 434 to 1,365 µs (Rust) and 810 to 2,481 µs (Python), and cannot carry 10,000-neuron 5 ms steps.
- **G1.** The one failed comparison is Brunel with 10,000 neurons on 1 thread with Rust in block 0. Wall-time cost was 0.260 ms for NCP 2 and 0.229 ms for NCP 1.0.1, while in-process overhead was 33 µs for NCP 2 and 237 µs for NCP 1.0.1. NEST's own step work differed by −0.04 to +0.38 ms across coupled runs, including the raw round trip.
- **G3.** Wall-time cost for NCP 2 Rust at 10,000 neurons and Δ = 5 ms was 0.152, 0.200, and 0.549 ms across blocks (above 0.15 ms), while in-process overhead was 116 to 120 µs (G7). The remainder came from NEST step-time variation (0.05 to 0.47 ms for NCP 2, and −0.13 to +0.33 ms for the raw round trip). With 400 exchanges per run, wall-time differences cannot separate the two effects.

Whether coupling slows NEST's own work stays open. Protocol 4 defines that measure as exploratory, and its sign varies across configurations and blocks.
Full tables are in [`results-5/summary.md`](results-5/summary.md), and `figures.py` draws the figures from `results-5/analysis.json`.

## Why run 1 is superseded

In PyNEST 3.10, each read of a spike recorder's `n_events` or `events` copies all events recorded so far.
Run 1 read the recorder after every interval, so readback dominated both `chunked` and NCP arms (at 10,000 neurons, 4 threads, Δ = 1 ms, `nest.Run` took 1.36 ms while readback added 8.6 ms).
Protocol 2 reads counts from `local_spike_counter` and new spikes from recorder ASCII files at constant cost per interval, and checks both against the recorder total.
Run 1 stays in [`results/`](results) as an unbiased historical record that is too noisy for large-network NCP costs. Its 9 failed runs are the 10,000-neuron 5 ms D4 runs that NCP 1.0.x refused above 64 KiB.

## Files

| Path | Content |
| --- | --- |
| `PROTOCOL*.md`, `PROTOCOL*.sha256` | The fixed protocols and their digests |
| `run.py`, `content_run.py`, `run3.py`, `run4.py` | The runners; each resumes after an interruption; `run4.py --protocol 5` runs protocol 5, and `content_run.py --protocol 2` the content protocol 2 |
| `analyze.py`, `analyze_content.py`, `analyze_content2.py`, `summary.py`, `analyze3.py`, `analyze4.py`, `figures.py` | The analyses, the tables, and the figures of protocol 5 |
| `harness/` | The networks, the NEST owners, the Python and Rust hosts of NCP 1.0.1 and NCP 2, the raw round trip, the MUSIC peer, the content checks (`content.py`, `content2.py`), and the clock probe |
| `results/`, `results-2/`, `results-content/`, `results-3/`, `results-5/`, `results-content-2/` | Schedules, environments, every run, and the analyses; `results-5/figures/` holds the figures |
| `results-4-pilot/` | The 43 attempts of protocol 4 that led to protocol 5; a pilot record, not results |
| `music-threads/` | The reproduction of the MUSIC result with more than one thread |
| `profiling/` | Where the time of an NCP 2 exchange goes inside the NEST process |
