#!/bin/sh
# The advisory gate of NCP 2: cargo-deny checks the lockfiles of the Rust core crate
# (rust/Cargo.lock) and of the Rust Zenoh binding (bindings/zenoh/rust/Cargo.lock) against the
# RustSec advisory database, with the policies scripts/ncp2-deny-core.toml and
# scripts/ncp2-deny-zenoh.toml: advisories, licenses, banned features, and sources.
#
# The core has no exception. Each exception of the binding must match a package of its lockfile,
# and one of them holds only while Zenoh's compression is off: a self-test enables that feature
# in a copy of the binding's manifest and requires the policy to refuse it.
#
# The workflow .github/workflows/ncp2-advisories.yml runs this script on each change of a lockfile
# or a policy, and every week, because a new advisory can apply to a lockfile that did not change.
#
# Usage: scripts/check_ncp2_advisories.sh [--offline]
# Needs cargo-deny 0.19.9. Without --offline, the script updates the RustSec advisory database
# checkout on branch main in $HOME/.cargo/advisory-dbs (avoiding cargo-deny's multi-branch ref
# selection bug) and then runs cargo-deny with --disable-fetch against that exact checkout; with
# --offline, it scans the existing local checkout without network access.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$root"

offline=""
case "${1:-}" in
    "") ;;
    --offline) offline="--offline" ;;
    *) echo "usage: scripts/check_ncp2_advisories.sh [--offline]" >&2; exit 2 ;;
esac

version=$(cargo deny --version)
if [ "$version" != "cargo-deny 0.19.9" ]; then
    echo "this gate needs cargo-deny 0.19.9, found: $version" >&2
    exit 1
fi

advisory_root="$HOME/.cargo/advisory-dbs"
default_db="$advisory_root/advisory-db-3157b0e258782691"
if [ -z "$offline" ]; then
    mkdir -p "$advisory_root"
    if [ -d "$default_db/.git" ]; then
        git -C "$default_db" fetch --quiet --depth 1 origin +refs/heads/main:refs/remotes/origin/main
        git -C "$default_db" checkout --quiet -B main refs/remotes/origin/main
    else
        rm -rf "$default_db"
        git clone --quiet --depth 1 --branch main --single-branch \
            https://github.com/RustSec/advisory-db.git "$default_db"
    fi
fi

# deny MANIFEST POLICY LOG: run every check of cargo-deny against the local database and keep its
# output in LOG.
deny() {
    # shellcheck disable=SC2086 # $offline is a single flag or empty
    cargo deny --color never --manifest-path "$1" --locked $offline --all-features \
        check --config "$root/$2" --disable-fetch >"$3" 2>&1
}

# Resolve the exact advisory database directory that cargo-deny opens for MANIFEST and POLICY.
advisory_db_for() {
    # shellcheck disable=SC2086 # $offline is a single flag or empty
    cargo deny -L debug --color never --manifest-path "$1" --locked $offline --all-features \
        check --config "$root/$2" --disable-fetch advisories 2>&1 \
        | sed -n 's/.*loading advisory database from //p' | head -n 1
}

database=""
for crate in core zenoh; do
    case $crate in
        core) manifest=rust/Cargo.toml ;;
        zenoh) manifest=bindings/zenoh/rust/Cargo.toml ;;
    esac
    echo "== $manifest with scripts/ncp2-deny-$crate.toml"
    if ! deny "$manifest" "scripts/ncp2-deny-$crate.toml" "$work/$crate.txt"; then
        cat "$work/$crate.txt" >&2
        echo "the advisory gate failed for $manifest" >&2
        exit 1
    fi
    if grep -q "advisory-not-detected" "$work/$crate.txt"; then
        cat "$work/$crate.txt" >&2
        echo "an exception of scripts/ncp2-deny-$crate.toml matches no package of the lockfile: remove it" >&2
        exit 1
    fi
    if grep -q "unknown-advisory" "$work/$crate.txt"; then
        cat "$work/$crate.txt" >&2
        echo "scripts/ncp2-deny-$crate.toml references an advisory missing from the scanned database" >&2
        exit 1
    fi
    if ! grep "advisories ok" "$work/$crate.txt"; then
        cat "$work/$crate.txt" >&2
        echo "cargo-deny gave no summary line for $manifest" >&2
        exit 1
    fi
    scanned=$(advisory_db_for "$manifest" "scripts/ncp2-deny-$crate.toml")
    if [ -z "$scanned" ] || [ ! -d "$scanned" ]; then
        echo "could not identify the advisory database scanned for $manifest" >&2
        exit 1
    fi
    if [ -n "$database" ] && [ "$database" != "$scanned" ]; then
        echo "advisory database mismatch: $database vs $scanned" >&2
        exit 1
    fi
    database="$scanned"
done

revision=$(git -C "$database" rev-parse HEAD 2>/dev/null || true)
if [ -z "$revision" ]; then
    echo "could not resolve git revision of advisory database $database" >&2
    exit 1
fi
origin_main=$(git -C "$database" rev-parse --verify origin/main 2>/dev/null || true)
if [ -n "$origin_main" ] && [ "$revision" != "$origin_main" ]; then
    echo "advisory database $database is at $revision, not origin/main ($origin_main)" >&2
    exit 1
fi
echo "RustSec database ($database) revision: $revision"

echo "== self-test: the binding's policy refuses Zenoh's compression"
# A copy of the binding's manifest that enables zenoh/transport_compression, beside links to its
# sources, its lockfile, and the core crate. Features are not in the lockfile, so it still holds.
mkdir -p "$work/tree/bindings/zenoh/rust"
ln -s "$root/rust" "$work/tree/rust"
for entry in Cargo.lock README.md src examples; do
    ln -s "$root/bindings/zenoh/rust/$entry" "$work/tree/bindings/zenoh/rust/$entry"
done
sed 's/features = \["transport_tcp", "transport_tls"\]/features = ["transport_tcp", "transport_tls", "transport_compression"]/' \
    bindings/zenoh/rust/Cargo.toml >"$work/tree/bindings/zenoh/rust/Cargo.toml"
if cmp -s bindings/zenoh/rust/Cargo.toml "$work/tree/bindings/zenoh/rust/Cargo.toml"; then
    echo "self-test: the Zenoh dependency of bindings/zenoh/rust/Cargo.toml changed; update the self-test" >&2
    exit 1
fi
if deny "$work/tree/bindings/zenoh/rust/Cargo.toml" scripts/ncp2-deny-zenoh.toml "$work/mutant.txt"; then
    echo "self-test failed: the binding's policy admits zenoh-transport/transport_compression" >&2
    exit 1
fi
if ! grep -q "feature-banned" "$work/mutant.txt" || ! grep -q "transport_compression" "$work/mutant.txt"; then
    cat "$work/mutant.txt" >&2
    echo "self-test failed: the policy refused the copy for another reason" >&2
    exit 1
fi
echo "the policy refuses zenoh-transport/transport_compression"

echo "NCP 2 advisory gate passed"
