# Linux local exchange check 1

Question: do two isolated Python processes on one Linux Docker engine agree with a direct integer model, including after a reply disappears? This is a finite functional test. It is not a latency, capacity or failure-rate measurement. It cannot qualify multiple machines, wireless traffic, a production service, physical actions, or an independent implementation.

Use two unprivileged containers at a time. Limit each to one CPU and 1 GiB. Use the pinned Linux Python image and the pinned eclipse-zenoh 1.10.2 wheel for the engine architecture. Use one dedicated internal IPv4 bridge with an isolated gateway and no host ports. Bind the owner to its private address only. Use fixed peer endpoints. Disable discovery, gossip and transport compression. Require mutual TLS, name verification and a default-deny certificate policy on both Zenoh peers. TCP uses frame digests on this isolated link, not TLS. Start fresh processes and certificates for each mode. Do not share a live opening.

## Schedule

Run ordinary Python, then optimized Python. Both peers use the same mode. Pilot with seed 73 and 17 steps in each long session. Never count a pilot as the full test. In each full mode run seeds 101, 211, 307, 401, 503, in order. Use 4,096 steps in each long session. For each seed use these four fresh sessions, in order:

1. Zenoh, long. Suppress the first reply to step 2. The client must repeat the exact request once. The owner must return the retained bytes without another application entry. Finish the session normally.
2. Zenoh, lost. Suppress both replies to step 4. Expect one exact retry, then `local.timeout` and unknown execution.
3. TCP, long. Deliver all responses and close normally. No retries.
4. TCP, lost. Close the connection instead of sending the step 4 reply. Expect `local.closed` and unknown execution. No retries.

Use one outstanding exchange, two queued tickets including the active one, at most 4,096 charged bytes and a 60-second owner lease. Before each run reject an ill-typed request. Fill both slots, then check refusal of a third submission. Preserve the queued suffix after terminal uncertainty as **unsent**. Do not repeat the action in a new opening. All faults are deliberate response omissions at the owner boundary. They are not packet loss measurements.

Tick `t` starts at 1. Submit `[t, seed]`. Start the integer kernel at `seed`. On entry record the tick and the identity of that exact request. Add `seed + t` to the state, then return `[t, state, state + t]`. The client checks every result against `state = (t + 1) × seed + t × (t + 1) / 2`. Verify each response's sequence, request identity and acknowledgement chain, including opening and close. Compare ordered request, delivered response, kernel entry and result digests. Check the observed tick list directly. A start is not proof of an external effect.

Full totals across the two modes: 40 openings; 82,000 application entries; 81,980 checked step replies; 20 unknown steps; 20 unsent suffix tickets; 20 exact retries; 40 suppressed responses. The 20 normally closed sessions each have a close exchange. Require every case in order, both peer logs, matching input identities and successful process exits. Reject missing or extra records, timeouts outside the plan, failed checks or a changed input. Keep failures and start a new directory for another attempt. No replacement or timing exclusions. An absent platform prerequisite is **NOT RUN**, not a pass.
