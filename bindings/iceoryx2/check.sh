#!/bin/sh
# Local IPC only. Install Rust 1.89.0 with rustfmt and clippy and set PYTHON
# to a Python 3.11+ interpreter with the matching wheel. No service discovery.
set -eu
base=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$base/../.." && pwd)
PYTHON=${PYTHON:-python3}
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-2}"
"$PYTHON" -I -c 'import importlib.metadata as m, sys
if sys.version_info < (3, 11) or m.version("iceoryx2") != "0.11.0":
    raise SystemExit("expected Python 3.11+ with iceoryx2==0.11.0")'

# Use an absolute interpreter path when the caller passed a relative venv path.
PYTHON=$("$PYTHON" -I -c 'import sys; print(sys.executable)')
cd "$base"
cargo +1.89.0 fmt --all --check
cargo +1.89.0 clippy --locked --all-targets --all-features -- -D warnings
cargo +1.89.0 test --locked --no-default-features -- --test-threads=2
cargo +1.89.0 test --locked --all-features -- --test-threads=2
cargo +1.89.0 build --locked --example exchange
target=$(cargo +1.89.0 metadata --locked --format-version 1 --no-deps |
    "$PYTHON" -I -c 'import json, sys; print(json.load(sys.stdin)["target_directory"])')
export PYTHONPATH="$root/python:$base/python"
"$PYTHON" -P -s python/test_exchange.py "$target/debug/examples/exchange" -v
"$PYTHON" -P -s -O python/test_exchange.py "$target/debug/examples/exchange" -v
echo "Local NCP iceoryx2 checks passed"
