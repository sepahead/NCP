# Can the selected Engram service drive the selected CREBAIN body?

Application check A1, 28 December 2026. This is a small deterministic integration test, not a latency study. An earlier development example replaced the Cargo source in a copy of the body. That was useful for development, not evidence that the released application sources select the same SDK. This check allows **no dependency override**.

## Before the run

Use the [NCP SDK](https://github.com/sepahead/NCP/tree/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0) at `52716db0f7448b1caf7ddc1bb9ddd788d34f69a0`, the [CREBAIN simulation](https://github.com/sepahead/crebain/tree/89ef72fe93ef155a39794dee6f580e0a23848308/src-tauri/crates/ncp-simulation) at `89ef72fe93ef155a39794dee6f580e0a23848308` and the standalone Engram service at `836a6239`. The last source needs separate access. Record its full verified revision with the private result. Do not use its backend, a mirror or a separately installed SDK. Use clean, trusted checkouts and a fresh build directory. Check the resolved packages against the full SDK Git object. Check the actual implementation name and contract on every opening.

Run the [original lab](../../python/examples/topology_lab.py) in this order for each native build: 1 kernel to 1 world, 1 to 2, 2 to 1 and 2 to 2. NEST 3.10.0 uses `engram.nest` 1.0.0. NEST 3.11.0 uses 1.1.0. Both use one thread per neural kernel. One mutable kernel owns both populations. The host uses at most two workers. Each CREBAIN process advances one simulated drone. A local `lab.reducer` owner makes one proposal per world. It is not CREBAIN's native controller contract. This test is separate from CREBAIN's neuron-level routing example.

1. Run eight 20 ms steps, using the original seeds (kernel index plus one). Use a serial traversal and a fresh scheduled traversal. Require the same decoded observations, commands, states and terminal results on the same build. Do not compare response identities across fresh openings. Check the identities **within** each recording and the links between recordings.
2. Whenever there are two worlds, repeat in a fresh process and hide the second world's step 2 reply after recording it. Both worlds must have returned `ok`. The client must identify the hidden request, report an unknown start and refuse steps 2 and 3. Do not finish the partial run. Never count the stored reply as one the client observed.
3. Require 47 distinct recordings per build, no extra or missing exchanges, and exactly 1 ms of unread neural time at the end of each complete run. Reject swapped roles, spliced readings and the wrong SDK. Stop on the first failure. Retain the failed directory. Recheck successful records with ordinary and optimized Python. Do not pool builds, count ticks as independent trials or infer a speed ranking.

## Run it

Set `SDK`, `CREBAIN` and `ENGRAM` to absolute trusted checkout paths, `ENGRAM_SHA` to the reviewed full revision, and `NEST310` and `NEST311` to the corresponding Python paths. The Cargo cache must hold the locked Git and registry dependencies. From this directory:

```sh
set -eu
out=$(mktemp -d)
export RUSTUP_TOOLCHAIN=1.91.1 CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=2
export CARGO_TARGET_DIR="$out/target"
crate="$CREBAIN/src-tauri/crates/ncp-simulation"
sha=52716db0f7448b1caf7ddc1bb9ddd788d34f69a0
python3 -IBS "$SDK/scripts/check_ncp2_consumers.py" --commit "$sha" rust "$crate/Cargo.toml"
python3 -IBS "$SDK/scripts/check_ncp2_consumers.py" --commit "$sha" python "$ENGRAM/packages/ncp2-nest/pyproject.toml" --checkout "$SDK"
cargo build --offline --locked --release --manifest-path "$crate/Cargo.toml" --bin crebain-ncp-simulation
body="$CARGO_TARGET_DIR/release/crebain-ncp-simulation"
check() {
  py=$1; ver=$2
  for mode in run read read-opt; do
    flags=-IBS; action=$mode
    if [ "$mode" = read-opt ]; then flags=-OIBS; action=read; fi
    "$py" "$flags" check.py "$action" "$ver" "$out/$ver" --sdk "$SDK" \
      --engram "$ENGRAM" --engram-sha "$ENGRAM_SHA" --crebain "$CREBAIN" --body "$body" > "$out/$ver-$mode.json"
  done
  cmp "$out/$ver-run.json" "$out/$ver-read.json"
  cmp "$out/$ver-run.json" "$out/$ver-read-opt.json"
}
check "$NEST310" 3.10.0
check "$NEST311" 3.11.0
```

Keep the output outside the source trees. `read` checks the original recordings, not a new simulator launch. The offline reader can confirm both successful replies, but only the live adverse test observes the local timeout and the refusal to advance. The serial and scheduled paths share simulator implementations. This does not test independent authors, a real robot, the public network or restart recovery.
