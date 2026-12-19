# Can we reproduce the difference with more than one thread?

This is a development check of an existing observation. The outcome of the older study
was known when we chose this question. No independent confirmation or timing claim is intended.

Keep the six input files in [the source list](replay.sha256) at NCP source
`4dc4746c440ec8e4ca75b5f068ce00d634f69ae7`. Use a local Python 3.11 installation of NEST 3.10.0,
NumPy 1.26.4, MUSIC 1.2.1 and Open MPI 5.0.10. For each of the seeds 20261025, 20261026 and
20261027, build the Brunel network of 1,000 neurons. Use one millisecond between exchanges,
a simulation resolution of 0.1 ms and 2,000 ms of simulated time. Run one, two, four and
eight NEST threads. Use two connection forms, individual connections and a single list.
Run all 24 cases in that order. Keep failed launches. Do not select or replace a seed.

Compare the receiver with the recorder in the **same run**. More threads can change virtual
processes and random number streams. No equality across thread counts is assumed. The seed
makes a controlled comparison possible on a fixed build. It supplies no independence premise.

Count each pair of channel number and time on the simulator grid, including repeated events.
Subtract the first cell identifier to obtain the channel. Convert the peer time from seconds
to milliseconds. Reject values more than 0.00005 ms from a grid point. A pass requires the same
multiplicity of every pair. Compare the total, the time counts without channel labels and the
number of channels with their entire spike train intact. With no events the comparison fails.
An exit code of zero from the launcher says only that the data were written. A mismatch must
produce a nonzero result from the comparison after it has recorded **all** the cases.

A disagreement can locate a problem in this configuration. It cannot say which component
caused the error or establish a limit of MUSIC on other builds. No NCP code runs on this link.
