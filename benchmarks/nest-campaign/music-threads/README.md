# MUSIC event content with more than one NEST thread

This directory reproduces a finding of 22 October 2026: in this build, the MUSIC event stream from NEST carries the exact spike content only with one NEST thread.

## Which cell actually fired?

A controller can steer left on a spike from one cell and right on a spike from another.
The total count can stay the same when those two cells exchange roles. Check the cell and
the time of every event before using the exchange to compare speed.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../../docs/figures/ncp2/ncp2-music-trains-dark.svg">
  <img src="../../../docs/figures/ncp2/ncp2-music-trains-light.svg" alt="At four NEST threads we received the train of cell 3 on channels 0 through 3 and the train of cell 7 on 4 through 7. Over eight seeds 1000, 500, 250 and 125 channels matched at one, two, four and eight threads." width="960">
</picture>

We reran both connection forms on 19 December 2026. See the [original plan](REPLAY.md)
and [extension](EXTENSION.md). The reference for the link is the local spike recorder in
**the same simulation**. We have no ground truth here for the biological model.
NEST assigned the first cell identifier 1. Subtract 1 from each sender identifier.
The resulting channel numbers start at zero. MUSIC supplies channel numbers directly.
The [NEST 3.10 manual](https://nest-simulator.readthedocs.io/en/v3.10/models/music_event_out_proxy.html)
describes the assignment through `music_channel`. A train is the sorted list of spike times
of one channel, with duplicates retained.

In the first four-thread example the recorder has 116,858 spikes and the receiver has
116,888. There are 87,025 missing and 87,055 extra pairs of channel and time. Only
116,858 − 87,025 = 29,833 events match. For each pair, match the smaller of the two
multiplicities. Add the unmatched local copies to the missing count and the unmatched
remote copies to the extra count. The difference between the two totals is just 30.

### Eight runs per setting

Each row below applies separately to individual and list connections. The two forms
agreed in all 32 paired comparisons, including both event digests. Do not double the
sample size. The columns give the mean, sample standard deviation (SD, divisor 7),
median and range over seeds. All counts refer to a complete two-second simulation.
One-thread runs had exact delivery in 8 of 8 runs for each form. Each other setting had
0 of 8. The indicated number of channels matched in **every** run of each setting.

| Threads | Exact channels | Events | Mean | SD | Median | Range |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 1 | 1,000 | missing or extra | 0 | 0 | 0 | 0–0 |
| 2 | 500 | missing | 58,072.625 | 14.976 | 58,073 | 58,053–58,101 |
| 2 | 500 | extra | 58,057.250 | 22.179 | 58,050.5 | 58,028–58,089 |
| 4 | 250 | missing | 87,044.125 | 40.098 | 87,045 | 86,972–87,097 |
| 4 | 250 | extra | 87,027.250 | 63.003 | 87,052 | 86,890–87,094 |
| 8 | 125 | missing | 101,560.750 | 59.440 | 101,553.5 | 101,494–101,677 |
| 8 | 125 | extra | 101,556.375 | 89.900 | 101,555 | 101,438–101,698 |

### A pattern found after inspecting the records

Denote the number of threads by `T` and channels by `i` from 0 to 999.
Within a run all 1,000 recorded trains were distinct. The entire train on channel `i`
matched the recorded train at index `T × (floor(i / T) + 1) − 1`. Here `floor` rounds down.
For example, at `T = 4` the receiver gets four copies of cell 3, then four of cell 7.
Only the final channel of each group is correct. Since each tested `T` divides 1,000,
there are exactly `1,000 / T` such channels. Relabelling cannot restore the lost trains.

This description fits all 64,000 channel comparisons. We noticed the pattern in the first
seed **after seeing the data**. The formula is a description of these logs. It need not
hold for another network size, timing grid, build, rank arrangement or proxy.
The [output proxy](https://github.com/nest/nest-simulator/blob/v3.10/models/music_event_out_proxy.h)
declares one node per process. The [handler](https://github.com/nest/nest-simulator/blob/v3.10/models/music_event_out_proxy.cpp)
forwards spikes to MUSIC. The end-to-end comparison alone cannot assign the discrepancy to
either component. A useful next test would compare the event identities at the input to
the proxy, the calls into MUSIC and the receiving callback. The result gives no evidence
about a wireless link or an NCP speed advantage. No NCP messages travel on this path.

### Repeat the tests

We used Mac16,5, Apple M4 Max, macOS 26.5.1 on arm64. The NEST interpreter was Python 3.11.15.
Keep `PREFIX` set to the install prefix described below. Run the following in this directory.
Use a fresh directory name for each capture. The launcher writes both event files and the
exit status for each run. Its successful exit means the processes ran. The comparison
returns **1** after all 64 cases if any delivery differs. A changed table needs a new review.
The separate reproduction command returns zero for an exact reconstruction of the retained
table, even though that table reports 48 mismatches.

```sh
shasum -a 256 replay.csv trains.jsonl.xz
python3 -IBS trains.py
python3 -OIBS trains.py
python3 -IBS replay.py
python3 -OIBS replay.py
"$PREFIX/bin/python" -IBS replay.py ./capture --launch --output ./fresh.csv
cmp fresh.csv replay.csv
python3 -IBS trains.py --pack ./capture ./fresh.jsonl.xz
```

The 64 launches used [compare.py](compare.py) on the pinned sources in two batches of
24 and 40, followed by `replay.py CAPTURE --output FILE` on their combined directory.
The `--launch` option automates the same launch order. For each event, convert MUSIC seconds
to milliseconds, multiply milliseconds by 10 and round to the nearest grid index.
Reject a displacement above 0.00005 ms, a time outside the grid 0 to 20,000, an invalid
channel, unequal sender and time list lengths or an empty run. Compare event counts,
time-only counts, train equality and the digest of sorted triples of channel, time index
and multiplicity. A synthetic control moves a spike to a wrong channel without changing
the time count. Other controls cover reordering, a lost duplicate, missing data, bad
channels, a nonfinite time and an off-grid spike.

The [table](replay.csv) has SHA-256 `3800af403c1ed707604b54393fc17b3577bcd6a186412c064242607f1a425cb5`.
The [event archive](trains.jsonl.xz) has SHA-256
`b9228b8e50d2776788a640e0a8812957620c1a3b534617f7bafa9afc80b9483a`.
Each compressed JSON line is an array of seed, thread count, connection form, recorder
and receiver. The last two fields each hold 1,000 arrays of sorted integer time indices.
They preserve the compared quantities, including repetitions. The conversion discards
file order and sub-grid rounding differences. Different compression software can give
different bytes. [trains.py](trains.py) recomputes counts by subtracting multiplicities
within each channel and compares **all** table fields and the table digest. This second
calculation shares the original run and the conversion to the grid. It cannot verify
the launch environment or a physical event independent of the recorder.

## Original setup

NEST 3.10.0 with MPI, MUSIC, and OpenMP, MUSIC 1.2.1, and Open MPI 5.0.10, built by `../../nest-coupling/environment/build-nest-music.sh`, on the Apple MacBook Pro (Mac16,5, M4 Max) of the other benchmark records.
[`music_nest.py`](music_nest.py) builds a network of the [campaign](../PROTOCOL.md), connects every neuron to one `music_event_out_proxy` on its own channel, runs 2 s, and writes NEST's own spike recorder events.
[`music_peer.py`](music_peer.py) receives every event on the matching MUSIC input port and writes each (channel, time) pair.
[`compare.py`](compare.py) starts both under `mpiexec` and compares the two multisets.
Run it with the Python of that environment, whose `bin` directory also holds `mpiexec` and `music`:

```text
PREFIX/bin/python compare.py NETWORK N THREADS DELTA_MS SEED [OUT_DIR]
```

It takes the networks and the MUSIC configuration template from [`../harness`](../harness). It writes its launch scripts, its configuration, and the two event files to OUT_DIR, or else to a temporary directory, which it removes after the comparison. The [content part](../PROTOCOL-CONTENT.md) of the campaign runs it with an OUT_DIR and reads the event files.

Set `CONNECT_FORM=list` to connect all neurons in one call with a channel list, the form of NEST's own MUSIC test `test_event_proxies_issue-696`.

## Earlier observation from October 2026

| Network | Neurons | Threads | Δ (ms) | Peer channels that carry their neuron's exact spike train | Recorded | Delivered |
| --- | --- | --- | --- | --- | --- | --- |
| `brunel` | 1000 | 1 | 1 | 1000 | 116882 | 116882 |
| `brunel` | 1000 | 2 | 1 | 500 | 116990 | 117010 |
| `brunel` | 1000 | 4 | 1 | 250 | 116893 | 116936 |
| `brunel` | 1000 | 8 | 1 | 125 | 116969 | 117136 |
| `alpha` | 1000 | 4 | 1 | not counted | 25925 | 26048 |

With T threads, n/T of n channels were exact. Most other channels carried a train that matched another neuron's train better than their own.
Even without the channel labels, about 28 percent of the delivered spike times differed from the recorded ones with four threads.
The totals also differed. The single-call connection form gave the same result as the per-neuron form.
The recorder in that comparison agreed with a separate run of NEST alone. This is a check of the records on the chosen inputs.

NEST's MUSIC test suite passed in this build. Its threaded test checks that the run finishes; it does not compare the delivered events with the simulation.
No NEST or MUSIC documentation that we found limits `music_event_out_proxy` to one thread. NEST 3.4 fixed the connection of MUSIC output proxies across several MPI processes, which is a different case.

## Consequence for coupling benchmarks

The NEST campaign records the delivered count next to NEST's recorded count for MUSIC runs with more than one thread and does not require them to agree.
The timing of those runs measures a coupling that does not deliver the simulated content.
The [content part](../PROTOCOL-CONTENT.md) of the campaign checks the content of MUSIC and of NCP for every network and thread count.
