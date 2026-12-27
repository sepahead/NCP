# Optional two-container Linux check

This [schedule](PROTOCOL.md) exercises the Python SDK on both sides of a real connection. Both containers share **one Linux kernel and one machine**. On Docker Desktop the kernel runs inside a VM. This does not test independent implementations, multi-host routing, physical hardware or latency.

The [owner and client](endpoint.py) use the same typed operation over two links. TCP uses an internal bridge. Zenoh uses fixed peers, mutual TLS and an access policy for each peer and one query key. Both peers check that transport compression and discovery are off. Each container has one CPU and 1 GiB of memory. No port is published. The owner binds to its isolated address, not a wildcard. The runner explicitly permits this private connection. Do not reuse this TCP configuration on an untrusted network.

## Requirements

- Non-root user with permission to run a local Linux Docker Engine 28 or later. Use an active context with a local Unix socket, no `DOCKER_HOST` override and a native `arm64` or `amd64` image.
- Python 3.11 or later and OpenSSL 3 on the host. Docker must support internal bridge networks with an isolated IPv4 gateway. The engine must allow a read-only bind mount from a private temporary directory under `/tmp`.
- The integrated Python SDK with checked calls and the Zenoh binding. Use a clean, committed checkout for a full run.

Prepare the image and wheel **before** the test. Use a separate output directory outside the checkout. The [runner](run.py) never pulls, installs or builds anything. The host needs access to the official registries only during preparation.

```sh
set -eu
work=$(mktemp -d /tmp/ncp-local.XXXXXXXX)
image=python@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c
arch=$(docker version --format '{{.Server.Arch}}')
case "$arch" in
  arm64) platform=manylinux_2_28_aarch64 ;;
  amd64) platform=manylinux2014_x86_64 ;;
  *) echo 'NOT RUN: unsupported engine architecture'; exit 3 ;;
esac
docker pull --platform "linux/$arch" "$image"
python3 -m pip download --only-binary=:all: --no-deps --platform "$platform" \
  --implementation cp --python-version 312 --abi abi3 -d "$work" eclipse-zenoh==1.10.2
```

[Python 3.12.12 slim Bookworm](https://hub.docker.com/_/python) supplies the interpreter. The [wheel digests](study.py) come from the [1.10.2 release files](https://pypi.org/project/eclipse-zenoh/1.10.2/#files). The host verifies the wheel before extracting it. The runner copies only named SDK modules, worker sources and wheel contents. Each peer checks this manifest and its interpreter mode. Both peer records identify the same plan and source digest.

## Pilot, run and verify

From the repository root, use a fresh directory for each attempt:

```sh
lab=benchmarks/linux-local
python3 -IBS "$lab/run.py" pilot "$work/pilot" --wheel "$work"/*.whl
python3 -OIBS "$lab/run.py" pilot "$work/pilot" --check
python3 -IBS "$lab/controls.py" "$work/pilot"
python3 -OIBS "$lab/controls.py" "$work/pilot"
python3 -IBS "$lab/run.py" full "$work/full" --wheel "$work"/*.whl --pilot "$work/pilot"
python3 -OIBS "$lab/run.py" full "$work/full" --check
```

`--check` reads local files without Docker. Use the original sources. A development pilot can supply a different integrated checkout with `--sdk PATH` on both run and readback. Such a pilot cannot qualify a different source revision. A missing engine, image, wheel or platform prerequisite returns **3 (NOT RUN)**. Other errors fail the run. Do not count an empty directory or a skipped check as a pass.

Keep the entire output directory. `plan.json` fixes the seeds, workload and input hashes. The four role logs record both interpreter modes. Entry lists come from the kernel callback, not the received replies. The [reader](study.py) checks the schedules, entry ticks, response and request chain summaries, expected results, terminal verdicts, process exits and object inventory. The [controls](controls.py) change copies in memory to test rejection of bad evidence. Digests identify bytes; they do not authenticate a report or prove storage durability.

`objects.jsonl` lists created, captured and removed objects. The runner labels only its own objects with `ncp.linux-local`. It reads back output files before removing the corresponding containers. It never removes an image. Each mode uses fresh one-day test certificates. Neither the CA private key nor the other peer's private key enters a container. Keys are temporary and must not enter the retained output. If an interruption leaves objects behind, inspect the exact IDs, labels and captured output before removal. Do not prune shared resources.
