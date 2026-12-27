# When does an activity bit hide a delivery error?

This is a secondary read of the [ten MUSIC cases](records/music.jsonl.xz). The event
and train findings were known before this question. Keep all five seeds per thread count
and both paths. Use one paired run per seed, not individual bins as replicates. This is
not a new simulator run, a timing comparison or an NCP exchange.

Follow the distinctions in the [pid-rs study](https://github.com/sepahead/pid-rs/blob/1b8faa3af089abda6bdfdc55502ba9afeda09a5c/audit/research/partition-agreement/README.md)
and its [reader](https://github.com/sepahead/pid-rs/blob/1b8faa3af089abda6bdfdc55502ba9afeda09a5c/audit/research/partition-agreement/trains.py).
That study reused an [earlier 64-case archive](https://github.com/sepahead/NCP/tree/479ae410bc30695eb531def32239f5ed33eb0a09/benchmarks/nest-campaign/music-threads).
The present calculation uses only the ten cases from the [new plan](MUSIC-PROTOCOL.md).
It counts errors directly. It does not compute a partial information decomposition.

1. Keep cell identities fixed. Count missing and extra copies by cell and 0.1 ms grid time.
2. Compare complete trains on their assigned channels. Separately, treat each train as a label.
   When every local train is distinct, a one-to-one dictionary can accept at most one
   channel per distinct received label. That number is attainable by choosing one representative
   of each label. It does not tell a controller which cell fired.
3. Mark each channel active if at least one spike occurs in a right-closed millisecond
   interval. Grid steps 1 through 10 are the first interval. Step 11 starts the second.
   Do not confuse event time with the first reply that makes an event available.
4. Count false alarms on locally quiet intervals and misses on locally active intervals.
   Report how many extra events were collapsed within occupied bins. Check a second
   occupancy calculation independently. Keep the original event criterion even if all
   activity bits agree. Refuse missing runs, duplicate or malformed input and inconsistent counts.

Run `python3 -IBS activity.py` and `python3 -OIBS activity.py` from this directory.
The script checks the complete retained readback first. A completed analysis does not
turn a failed link comparison into a pass.

## The same 764 spikes at two resolutions

At seed 20261285, with two NEST threads, the recorder and the peer each counted 764 spikes.
The [event comparison](README.md#equal-totals-different-cells-on-the-music-link) found 378
missing and 378 extra copies. The activity check saw 335 misses and 335 false alarms.
Of 12,800 channel intervals, 429 were active on both sides and 11,701 were quiet on both.
There were no repeated events within a channel interval on either side. Thus 43 intervals
were active on both sides but contained different spike times.

In all five two-thread proxy cases, 64 of 128 channels matched literally. The best
one-to-one label assignment also matched only 64. Across these five cases the mean
miss fraction was 43.57% of locally active intervals (sample SD 0.86 percentage points).
The mean false alarm fraction was 2.76% of locally quiet intervals (sample SD 0.04 points).
Neither the one-thread proxy nor the direct replay at either thread count had any bit errors.
The synthetic controls include a channel swap that a dictionary can undo and a repeated
spike that an activity bit cannot detect.
