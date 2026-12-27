# Go exchange witness · NCP 2 revision 8

A small interoperability example, not an SDK, release qualification, third-party audit or security review. Written using only the specification, rules table, corpus and corpus README as project inputs, without consulting other implementations. Uses only the standard library on **64-bit Go 1.26** (tested with 1.26.4). No listener, network service or credentials.

## Run

From this directory, with the Go toolchain installed:

```sh
export GOMAXPROCS=2 GOWORK=off GOTOOLCHAIN=local GOPROXY=off
# Tests read ../vectors.json; override with NCP_VECTORS.
go test -count=1 ./...
go vet ./...
go test -race -count=1 ./...  # where Go supports -race
bin=$(mktemp -d)
go build -o "$bin/" ./cmd/...

# Local two-process check, in bash or zsh. Set OWNER to a different
# executable (same contract and handler) to exercise another peer.
mkfifo "$bin/requests"
(set -o pipefail; "${OWNER:-$bin/owner}" <"$bin/requests" | "$bin/client" >"$bin/requests")
```

`client` writes only requests to stdout and reads responses from stdin. It requests 1 MiB, checks negotiation, a little-endian f64 echo, `step` conflict then a successful echo, ping and close. Diagnostics go to stderr; unexpected results exit nonzero. `-timeout 5s` is per exchange, **not** permission to retry after uncertainty. Library callers close both pipes on return from a terminal error/timeout to release any blocked I/O. A transport failure after sending can leave execution unknown.

`owner` uses the exact corpus contract bytes and fixed handler, no enabled features, a 65,536-byte maximum, and fresh random opening nonces. A pipe stays readable after `close` for duplicate checks until EOF. `-stop-after N` sends a nameless shutdown between frames after N replies, then exits. This is **not** the in-memory stopping state of §9.2.9. The external runner cannot issue that stop. Where the Python harness is already available, run `python -m ncp conformance --decoder "$bin/decoder" --owner "$bin/owner"`; the corpus README specifies exit **3** for the partial 9/10 stdio check. Run `go test -run TestOwnerScenarios -v` for all ten including stop.

`decoder CORPUS` takes repeated big-endian u32 bound, u32 length, frame entries. Each output line is `{"ok":false}` or an object with `ok`, wire `message` (including `att` and descriptors), `identity`, `arrays` (hex in attachment order), and `shapes` (`request`, `foreign`, `response`, `stream`). A valid frame need not be a valid message. Treat frames and their slices as immutable. Use `int` and `json.Number` with fraction/exponent for distinct wire number kinds.

`transcript FILE` checks small, unkeyed exchange logs in memory (v2 SHA-256, or legacy v1) and prints a JSON summary. It exits nonzero on problems. It checks digests, time, direction, version, request matching, per-opening order/ack, reply consistency, notices, unanswered requests and closure. `complete` refers to a session; `ok` also depends on file-level checks. This is not a general §10 verifier: no stream logs, keyed chains, application checks or inference about physical connections.

- Owner recordings track each arrival separately. A reply that needs a predecessor must use a copy recorded after that predecessor. Rejections and expiries consume earlier copies first and leave the chain intact. Each distinct successful opening has its own retained tip and must close for the session to be complete.
- Client recordings collapse retries only while waiting. The first matching response decides that attempt. A late successful `open` still counts for nonce checks but does not replace the accepted chain. For valid logs `requests` counts admissions, not attempts. §10.3 does not specify diagnostic counts for invalid records; the witness counts apparent admissions with ordering errors and reports those errors separately.
- Historical NCPT v1 only: a successful `open` may omit `nonce` if that session ID has just one distinct successful opening reply. Repeated identical copies are allowed. The report's `warnings` identifies the session and the missing evidence across restarts. Null or malformed nonces, mixed distinct openings with an omitted nonce, and missing nonces in NCPT v2 or live exchanges are not accepted.

## Evidence and interpretation

- Native tests cover 64 frame vectors, 39 message forms, 10 owner scenarios (82 replies, one stop and one replacement), 21 client scripts (51 expanded cases), and all expected summary fields of 93 unkeyed exchange transcript cases (11 v1, 82 v2). A keyed header without a key is rejected, not diagnosed in full. No disagreement observed in the compared fields. The executables do not load expected answers.
- Extra tests check 1,120 orderings of three identical arrivals, three success/expiry replies and the opening response against an exhaustive matching oracle, plus all 70 merges of two four-record ping/close exchanges under the same ID. Run `go test -run 'MatchingCopies|OpeningInterleavings' -v`. Other checks construct an open and inspect its reply without the codec, compare duplicate bytes and exercise fragmented pipes, negotiation, bad headers, stop, timeout and EOF.
- Scope excludes authenticated frames, transport security, stream state, general contracts/schemas, profiles, sockets and Zenoh. Lossy cases are simulated events only. The vectors alone do not check real pipe deadlines, all partial I/O, restart persistence, randomness quality, cross-process compatibility or performance. Passing them is not proof of compliance.
- §§6–7: request *format* is separate from admission. Foreign requests still need valid frames and arrays. The client checks the response version before trusting even a chain-bound notice. A declined `open` is not defined; this client treats it as a protocol error. Per §9.1.3 only the owner emits a bad-frame notice. Partial EOF is a transport loss.
