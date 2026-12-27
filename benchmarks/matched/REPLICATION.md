# Comparison boundaries and replication routes

## What constitutes a comparable call?

The [25 world arms](PROTOCOL.md) implement one synchronous request and one checked reply. A change of layer changes the service. For example, a raw digest does not retain a previous response. Compare **NCP against NCP** to evaluate carrier choice. Compare **NCP against SHA on the same carrier** to study the cost of the larger service. The latter includes framing, validation, retained state and library overhead. It is not an isolated measurement of one mechanism.

Use one authority, one outstanding operation, identical application inputs and the same checks on each reply. Keep process boundaries, payload ownership, queue limits, wait policy, retries, authentication, persistence and start accounting explicit. Report discovery separately. Require the same application outcome before interpreting a speed difference. A transport receipt does not establish that the simulation advanced.

The following systems have **no measured arm in the new schedules**. These are prerequisites for future comparisons, not predictions or implementation claims. Documentation reviewed 27 December 2026:

- [ROS 2 services](https://docs.ros.org/en/lyrical/Concepts/Basic/About-Services.html) can carry the small request and result. Use one service server, a persistent client, an equivalent message definition and one invocation at a time. Record the middleware, executor, worker count, callback groups, buffering and quality of service. Test a raw service separately from one that transports the full exchange. A topic publish or action submission is not a completed service call.
- [Fast DDS intra-process delivery](https://fast-dds.docs.eprosima.com/en/v3.6.3/fastdds/transport/intraprocess.html) can bypass the transport within a process. Do not compare this path with separate processes. Verify the actual path; a ROS 2 configuration does not establish that a particular DDS optimization ran. To compare with the local arms, implement a correlated request and reply. Match allocation, ownership, copies and callback scheduling. Measure a one-way notification separately.
- [YARP RPC](https://yarp.it/latest/rpc_ports.html) offers a message and its reply. Use one `RpcClient` and one `RpcServer` on a fixed carrier. Match process placement, binary representation and buffering. A streaming port with no reply is not the same operation. A reconnect needs a separate test of retained state and uncertain starts.
- [NRP-core](https://neurorobotics.net/Documentation/latest/nrp-core/page_sync_model_details.html) coordinates engine advances and DataPack exchanges. An isolated gRPC or HTTP echo is **not** a measurement or lower bound for that loop. Pair complete experiments with the same engines, time steps, transfer functions, cached values, observation boundaries and seeds. Compare time through the last required output. The local graph tests two ordered phases, not the whole platform.
- [MUSIC with NEST](https://nest-simulator.readthedocs.io/en/stable/interface_nest/using_nest_with_music.html) exchanges events between participants in a configured MPI job. This is not a per-step request and reply. Match rank layout, thread count, ports, channel mapping, grid, delay, read windows and drain rules. Check every event with multiplicity against a recorder in that run. A [separate retained experiment](../nest-campaign/music-threads/README.md) found whole repeated trains with multiple threads. No NCP messages traveled on that link. Neither its totals nor its timing rank the protocols.

## Speed by revision

Use the same clean source revision for the runner and the candidate. Check all gates first. Use the environment from the [pilot](README.md). The macOS runner uses the [existing conditions](../conditions.py). It waits for steady conditions and records each disturbance. Do not run other benchmarks in the same window.

Compare the ten earlier builds and the candidate on the zero-spike pipe operation. Each round shuffles 22 language and revision pairs. Use 20 rounds and seed `20261227`. Each Rust trial warms up 2,000 calls and measures 20,000. Python warms up 300 and measures 3,000. Use the original repeat limit of three attempts for disturbances. Keep all attempts. A missing valid trial prevents a complete comparison. A function count is a separate profile, not a latency sample.

```sh
set -eu
export CARGO_BUILD_JOBS=2
rev=$(git rev-parse HEAD)
test -z "$(git status --porcelain)"
b=benchmarks/comparison/speed-by-revision/run_bisection.py
"$py" -IB "$b" --also "$rev" prepare "$work/build"
"$py" -IB "$b" --also "$rev" run "$work/build" "$work/speed" --rounds 20 --seed 20261227 --python "$py"
"$py" -IB "$b" --also "$rev" count "$work/build" "$work/speed" --python "$py"
"$py" -IB "$b" --also "$rev" report "$work/speed"
"$py" -IBS "$lab/revisions.py" --also "$rev" "$work/speed" > "$work/all.json"
"$py" -OIBS "$lab/revisions.py" --also "$rev" "$work/speed" > "$work/checked.json"
cmp "$work/all.json" "$work/checked.json"
```

The [all-run check](revisions.py) includes each undisturbed run, even when the Python decoder parsed twice. Report the median and range across trials for both p50 and p99. Report both the ratio of medians and the median of within-round ratios. The older report excludes second parses. Do not overwrite it. As a positive control, check [the third historical run](../comparison/speed-by-revision/README.md#third-run):

```sh
"$py" -IBS "$lab/revisions.py" --historical benchmarks/comparison/speed-by-revision/results-3
```

That record has 400 trials. Including all Python runs gives a final-to-first median ratio of 0.909, compared with 0.913 after excluding seven runs.

## Optional historical roster

This route is not one of the primary studies. It repeats the **design** of [comparison 6](../comparison/PROTOCOL-6.md), including its 140 configurations and three blocks. It cannot satisfy the new six-block design or replace full content checks. In particular, the original clients checked array lengths or echoed headers, not every spike byte. Do not combine these outcomes with the measured spike study.

Use an existing clean NCP 1 checkout at `99e9adce147fe5bc770d2dcfe5f21cbd2274efeb` in `NCP1`. Use an empty results path for each command. On macOS, run the full validity checks and pilot with the current locked comparison tools first. Use the separate plotting interpreter for analysis. Use one Cargo job for the Rust Zenoh build. If a lockfile, clock probe or validity step fails, retain that failure and stop. Do not edit a frozen manifest or schedule. The historical runner creates its own schedule with the original protocol digest. Label the result as a **candidate replication**, with the actual source revision and tools, never as the original observation.

```sh
set -eu
export CARGO_BUILD_JOBS=1
test "$(git -C "$NCP1" rev-parse HEAD)" = 99e9adce147fe5bc770d2dcfe5f21cbd2274efeb
test -z "$(git -C "$NCP1" status --porcelain)"
test -z "$(git status --porcelain)"
c=benchmarks/comparison
"$py" "$c/run.py" "$work/roster-pilot" --python "$py" --ncp1 "$NCP1" --protocol 6 --smoke
"$py" "$c/run.py" "$work/roster-candidate" --python "$py" --ncp1 "$NCP1" --protocol 6
"$plot" "$c/analyze.py" "$work/roster-candidate"
```
