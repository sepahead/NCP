# Where is a channel discrepancy first visible?

Add this observation to the [MUSIC schedule](PROTOCOL.md#separate-music-link) before the first paired launch.
The archived mismatch is known. In an excluded setup check at seed 101, connect eight
`iaf_psc_delta` cells to one `music_event_out_proxy`. Use two local NEST threads and
request receptors 0 through 7 in cell order. Before `Prepare`, `GetConnections` reported
sources 2, 2, 4, 4, 6, 6, 8, 8. No events or MUSIC jobs were needed for that observation.

Before the first prediction run, fix these five test seeds: 20261281 through 20261285.
For both one and two threads, predict that the table maps each requested receptor `i` to
one-based source `T * (i // T + 1)`. For a separate control, predict that a query of
connections to the ordinary spike recorder reports each source once on both thread counts.

For each scheduled case, query both connection tables before `Prepare`. Retain each source,
receptor, target and target thread. Join proxy rows by receptor, never by the order of rows.
Require one row per requested receptor and exactly one target. For each channel, compare the
incoming train with the recorded train of the source in that row. Keep the prescribed channel comparison as the pass condition. Do not accept a
copied train just because the query predicts it.

Run the two-rank replay even if the first link delivered different events. Report both
paths separately. Use the same peer code and port width. Inject every local event at its
recorded time, retaining simultaneous and repeated events. Compare the injection log with
the recorder before scoring the replay. Count a missing or additional copy as a failure.
Use the final two seeds as held-out checks. A setup failure is not an event mismatch.
Exit 2 for an incomplete or invalid check and 1 for a complete check with discrepancies.

The connection query is an observation from NEST, not a trace inside its C++ event handler.
Even exact agreement with the prediction cannot prove where a channel assignment changes.
Do not infer a result for any other build. This test does not use NCP on either link.
