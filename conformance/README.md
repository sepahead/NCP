# NCP 2 conformance corpus

This directory holds the conformance vectors, generator, requirement map, and differential fuzzer
for [NCP 2](../spec/NCP-2.md) (revision 8).

| File | Content |
| --- | --- |
| [`vectors.json`](vectors.json) | The vectors of [NCP 2](../spec/NCP-2.md), revision 8: 64 frames, 39 messages, 4 authenticated frames, 10 owner scenarios, 21 client scripts (51 variants), 17 stream cases, 97 transcripts, 38 contracts, and 43 schema cases, each with its expected result. |
| [`generate.py`](generate.py) | Writes `vectors.json` and the package copy `python/ncp/vectors.json`. The vectors are generated. Do not edit them by hand. |
| [`requirements.json`](requirements.json) | Each normative line of the specification and of its two profiles, with the vectors, tests, model checks, and Lean claims that test it. [`check_ncp2_requirements.py`](../scripts/check_ncp2_requirements.py) requires an entry for each line and checks each reference. |
| [`fuzz.py`](fuzz.py) | Differential fuzzing: the Python decoder and message checks against another implementation. |

The [Go exchange witness](go/README.md) exercises a fixed contract without importing either SDK.
Run `python3 -IB scripts/check_ncp2_go.py` from the root for its supported subset and a real pipe test.
It covers 93 unkeyed transcript cases, not the four authentication cases or the whole protocol.

The recording format version and the wire protocol are different numbers.
`verify_with_openings` reports each response chain. The `openings` list from `ncp verify --json` shows the nonce, or `null` for a historical opening without one.
This exception never applies to a live opening or a version 2 file.
A valid recording does not prove which operations actually started.

## Test another implementation

1. Write a decoder program like [`decode_corpus`](../rust/examples/decode_corpus.rs). It reads a corpus file of entries: a 4-byte big-endian bound, a 4-byte big-endian length, and the frame. For each entry, it prints one line of JSON: the decoded message, its identity, its array bytes, and whether the message has the form of a request, a response, and a stream message.
2. Write an owner program like [`conformance_owner`](../rust/examples/conformance_owner.rs). It serves one session on its standard input and output, with the contract and the handler that `vectors.json` describes.
3. Run the vectors against both programs:

   ```sh
   python -m ncp conformance --decoder PROGRAM --owner PROGRAM
   ```

   The standard input interface cannot issue a stop. The supplied set runs nine of ten owner scenarios here.
   The command returns 3 for a partial check and 1 for a comparison failure.
   Check the remaining scenario through the owner's own stop interface.
   The native Rust test `owner_scenarios` requires ten scenarios, 82 replies, one stop, and one owner change.
   The Python SDK tests include the same eight-step stop scenario.
   The default reader checks the package vector digest, revision, and case counts.
   A custom file supplied with `--vectors` gives evidence for that file only.

4. Run the client cases against your client state machine, as [`rust/tests/conformance.rs`](../rust/tests/conformance.rs) does. They give the frames that the client receives and the verdict and state that it must reach.
5. Fuzz your decoder against the Python one:

   ```sh
   python3 conformance/fuzz.py --decoder PROGRAM --cases 200000
   ```

6. Drive your owner state machine with the oracle traces of [`../model/conformance.py`](../model/README.md), through the command protocol of [`model_owner`](../rust/examples/model_owner.rs).

[`../scripts/check_ncp2.sh`](../scripts/check_ncp2.sh) runs all of these for the Rust SDK, and CI runs that script.
