#!/bin/sh
# The local gate of NCP 2 (spec/NCP-2.md). The CI workflow .github/workflows/ncp2.yml runs it too.
#
# Usage: scripts/check_ncp2.sh [--quick]
# PYTHON names the interpreter to test (default python3; NCP 2 needs Python 3.11 or later).
# --quick runs 2,000 oracle traces, a model check with one fault, and 20,000 fuzzing cases,
# instead of 20,000 traces, two faults, and 200,000 cases. The check of the lockstep profile runs
# with one fault in both modes.
# Both modes require Lean. Only the full mode qualifies for an integration check.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
python=${PYTHON:-python3}
traces=20000
mode=full
faults=2
cases=200000
if [ "${NCP2_SKIP_LEAN:-0}" != 0 ]; then
    echo "NCP2_SKIP_LEAN is no longer supported. Lean is required." >&2
    exit 2
fi
if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != "--quick" ]; }; then
    echo "Usage: scripts/check_ncp2.sh [--quick]" >&2
    exit 2
fi
if [ "${1:-}" = "--quick" ]; then
    mode=quick
    traces=2000
    faults=1
    cases=20000
fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$root"

echo "== Rules, requirements, and vectors: generated or checked, never edited"
"$python" -I scripts/check_ncp2_rules.py
"$python" -I scripts/check_ncp2_requirements.py
"$python" -I conformance/generate.py "$work/vectors.json" "$work/package-vectors.json"
cmp conformance/vectors.json "$work/vectors.json"
cmp python/ncp/vectors.json "$work/package-vectors.json"

echo "== Module boundaries and the offline simulated-command export"
for pyflags in -IBS -OIBS; do
    "$python" "$pyflags" scripts/check_ncp2_modules.py
    "$python" "$pyflags" benchmarks/application-loop/verify.py
    "$python" "$pyflags" benchmarks/route-evidence/verify.py
done

echo "== Replay NEST content and fault reports with positive and adverse controls"
"$python" -I -S -B benchmarks/check_measurements.py
"$python" -O -I -S -B benchmarks/check_measurements.py
"$python" -I -S -B benchmarks/check_timings.py
"$python" -O -I -S -B benchmarks/check_timings.py
"$python" -IBS benchmarks/revision_ratios.py
"$python" -OIBS benchmarks/revision_ratios.py
"$python" -I -S -B benchmarks/readme_times.py
"$python" -O -I -S -B benchmarks/readme_times.py
"$python" -I -S -B benchmarks/coverage_ncp2.py > "$work/coverage.json"
"$python" -O -I -S -B benchmarks/coverage_ncp2.py > "$work/coverage-opt.json"
cmp "$work/coverage.json" "$work/coverage-opt.json"
"$python" -I -S -B benchmarks/nest-campaign/step-replay/analyze.py
"$python" -O -I -S -B benchmarks/nest-campaign/step-replay/analyze.py
echo "== Reproduce the retained MUSIC discrepancy, including every channel"
"$python" -I -S -B benchmarks/nest-campaign/music-threads/trains.py
"$python" -O -I -S -B benchmarks/nest-campaign/music-threads/trains.py

echo "== Paired Rust and Python NEST owners, MUSIC routes and candidate controls"
for check in benchmarks/nest-campaign/rust-owner/retained.py benchmarks/nest-campaign/rust-owner/activity.py \
             benchmarks/nest-campaign/gap-owner/replay.py benchmarks/nest-campaign/gap-owner/controls.py \
             benchmarks/matched/test_matched.py; do
    "$python" -IBS "$check"
    "$python" -OIBS "$check"
done

# The scientific schedule reader uses NumPy. The CI numeric job requires it;
# standard-library-only jobs explicitly report this separate check as not run.
if "$python" -IB -c 'import importlib.util, sys; sys.exit(int(importlib.util.find_spec("numpy") is None))'; then
    "$python" -IB benchmarks/qualification/test_routes.py
    "$python" -OIB benchmarks/qualification/test_routes.py
else
    echo "NEST schedule controls NOT RUN: install NumPy for the scientific gate."
fi

echo "== Rust core"
(
    cd rust
    cargo fmt --check
    cargo clippy --locked --all-targets -- -D warnings
    cargo test --locked --release
    cargo build --locked --release --examples
)
examples=$(cd rust && cargo metadata --format-version 1 --locked --no-deps | \
    "$python" -I -c 'import json, sys; print(json.load(sys.stdin)["target_directory"] + "/release/examples")')
export NCP_RUST_EXAMPLES="$examples"
echo "== Python SDK, Python $("$python" -c 'import sys; print(sys.version.split()[0])')"
for suite in test_ncp test_rounds test_topologies test_topology test_conformance test_profile_safety test_round_receipts test_calls; do
    "$python" -IB scripts/check_ncp2_python.py "$suite"
    "$python" -OIB scripts/check_ncp2_python.py "$suite"
done
echo "== Require complete searches, positive case counts and valid comparison inputs"
"$python" -I -S -B model/test_checks.py
"$python" -O -I -S -B model/test_checks.py

echo "== Modular composition: 40 closed-loop runs with optional modules and faults"
"$python" -IB scripts/check_ncp2_python.py test_composition
"$python" -OIB scripts/check_ncp2_python.py test_composition

echo "== The vectors against the Rust decoder and owner programs (python -m ncp conformance)"
status=0
(cd python && "$python" -m ncp conformance --decoder "$examples/decode_corpus" --owner "$examples/conformance_owner") > "$work/partial" || status=$?
cat "$work/partial"
test "$status" -eq 3
cat > "$work/expected" <<'EOF'
Partial check. Owner scenarios that need a stop interface: 1.
frames (decoder program): pass
owner program (9 of 10 scenarios run): pass
EOF
cmp "$work/expected" "$work/partial"

# The stdio runner cannot stop an owner. The native test must exercise that scenario.
(
    cd rust
    cargo test --locked --release --test conformance owner_scenarios -- --exact > "$work/scenarios"
    cat "$work/scenarios"
    grep -q '^test owner_scenarios \.\.\. ok$' "$work/scenarios"
    grep -q '^test result: ok\. 1 passed; 0 failed; 0 ignored;' "$work/scenarios"
)

echo "== Exhaustive model check of the SDK client and owner, up to $faults faults, with its mutation test"
"$python" -I model/simulate.py --faults "$faults"
"$python" -I model/simulate.py --faults "$faults" --self-test

# One fault in both modes: with two, the search grows beyond 3 million worlds (model/README.md).
echo "== Exhaustive check of the lockstep profile, up to 1 fault, with its mutation test"
"$python" -I model/lockstep.py --faults 1
"$python" -I model/lockstep.py --faults 1 --self-test

echo "== Exhaustive check of the rounds profile, up to $faults faults, with its mutation test"
"$python" -I model/rounds.py --faults "$faults"
"$python" -I model/rounds.py --faults "$faults" --self-test

echo "== Rust core search and separate lockstep and rounds examples"
rust_faults=$((faults + 1))
"$examples/rust_model_check" --self-test
"$examples/rust_model_check" "$rust_faults"
"$python" -I -S -B model/test_rust_timeout.py

echo "== The Rust owner against the Python owner, $traces traces"
"$python" -I model/conformance.py --traces "$traces" --owner "$examples/model_owner"

echo "== Lean proofs of the owner and client models, warnings fatal"
(cd formal && lake build --wfail)
# Elan may install the pinned compiler on the first Lake invocation. Keep that
# progress output outside the strict, fresh proof checks, which reject stderr.
if [ "$mode" = full ]; then
    echo "== Replay the six separate simulated-command proofs and their controls"
    "$python" -IBS benchmarks/route-evidence/check_proof.py
fi
echo "== Compare the 48 reports from Lake and a fresh build of all reviewed proofs"
(cd formal && lake env lean -DwarningAsError=true Audit.lean) > "$work/axioms.txt"
cmp formal/expected/core-axioms.txt "$work/axioms.txt"
"$python" -I -S -B formal/test_formal.py
"$python" -O -I -S -B formal/test_formal.py
"$python" -I -S -B formal/check_formal.py
oracle="$root/formal/.lake/build/bin/ncp2-oracle"
echo "== The Python and Rust owners against the verified Lean model, $traces traces"
"$python" -I model/conformance.py --traces "$traces" --oracle "$oracle" --owner "$examples/model_owner"
echo "== The traces detect each known defect of an owner"
"$python" -I model/conformance.py --traces "$traces" --self-test --oracle "$oracle"
echo "== Lean client and transcript oracle against both Python and Rust SDKs"
(cd formal && "$python" -IB test_oracle.py && "$python" -OIB test_oracle.py)
echo "== Proof sensitivity to 51 isolated model changes"
(cd formal && "$python" -I mutants.py --check README.md)

echo "== Differential fuzzing of the decoders and message checks, $cases cases"
"$python" -I conformance/fuzz.py --decoder "$examples/decode_corpus" --cases "$cases"

if [ "$mode" = quick ]; then
    echo "NCP 2 quick checks passed. The full gate was not run."
else
    echo "NCP 2 full gate passed"
fi
