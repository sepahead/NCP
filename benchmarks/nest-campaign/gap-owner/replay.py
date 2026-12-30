"""Check the recorded RC8 observations without NEST, NumPy, Rust or an external process."""

from __future__ import annotations

import json
import math
import re
import struct
import sys
import tempfile
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import mean, stdev
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OWNER = HERE.parent / "rust-owner"
RECORDS = HERE / "records"
sys.path[:0] = [str(OWNER), str(ROOT / "python")]
import ncp
import retained
from retained import BUILDS, digest, require

SDK = "52716db0f7448b1caf7ddc1bb9ddd788d34f69a0"
PLAN = "f84cb8f7d9eab8808b584480124cace8e1e30ada82bcc5914bffc58257f003a2"
STUDY = "edd00fc44fc34d8aca01b163cd98d0ac0f3db02aa2a8d6bce09be9abac6a95df"
ROSTER = "f3bf7cec135d3076170ebd3d8f1715e49f65510c4f0ad98bc7dbf1446ac89112"
CONTRACT = "76c917339f627b31b0a84ba2173901dbc88efde6027c3cae59d42f473fc06fa2"
OWNERS = {"python": "ncp-python/2.0.0rc8", "rust": "ncp-rust/2.0.0-rc.8"}
DIRECT = ("disconnected", "whole", "stepped")
DRIVES = (170, 185, 200, 215, 230)
MODEL = "hh_psc_alpha_gap"
TICKS = 100
ARRAYS = ("senders", "steps", "offsets", "vm_senders", "vm_steps", "vm_values")
TYPES = ("u32", "i64", "f64") * 2


def exact(record):
    return json.dumps(record, allow_nan=False, separators=(",", ":"), sort_keys=True)


def parse(raw):
    def unique(pairs):
        data = dict(pairs)
        require(len(pairs) == len(data), "duplicate key")
        return data

    record = json.loads(raw, object_pairs_hook=unique)
    exact(record)
    return record


def same(a, b, label):
    require(exact(a) == exact(b), label)


def hashes():
    path = RECORDS / "SHA256SUMS"
    require(digest(path) == ROSTER, "different record list")
    names = ["gaps.zip", "owners.json", "owners.jsonl.xz"]
    require(sorted(p.name for p in RECORDS.iterdir()) == [path.name] + names, "extra or missing evidence")
    results = {name: digest(RECORDS / name) for name in names}
    require(path.read_bytes() == "".join(f"{h}  {name}\n" for name, h in results.items()).encode(), "changed record")
    require(digest(HERE / "PROTOCOL.md") == PLAN and digest(HERE / "study.py") == STUDY, "G1 source")
    return results


def f64(word):
    return struct.unpack("<d", struct.pack("<Q", word))[0]


def owner_rows(files, version, plan, stream):
    python, numpy = BUILDS[version]
    schedule = [[seed, t] for seed in range(20261271, 20261276) for t in (1, 2)]
    manifest = files[version]
    p = manifest["plan"]
    require(set(manifest) == {"plan", "sha256", "receipts"}, "owner manifest")
    require(sha256((exact(p) + "\n").encode()).hexdigest() == manifest["sha256"], "owner plan hash")
    require(set(manifest["receipts"]) == {f"{s}-{t}" for s, t in schedule}, "owner receipt roster")
    require(all(re.fullmatch("[a-f0-9]{64}", s) for s in manifest["receipts"].values()), "receipt hash")
    require(re.fullmatch("[a-f0-9]{64}", p["extension_sha256"]), "Rust extension")
    require(len(p["sources"]) == 45, "incomplete source manifest")
    for path, source in p["sources"].items():
        require(not Path(path).is_absolute() and ".." not in Path(path).parts, "input path")
        require(re.fullmatch("[a-f0-9]{64}", source), "source hash")
    same(p, dict(revision=SDK, nest=version, pilot=False, python=python, numpy=numpy,
                 schedule=schedule, sources=p["sources"], extension_sha256=p["extension_sha256"]), "owner inputs")
    sources = {**p["sources"], "benchmarks/nest-campaign/gap-owner/PROTOCOL.md": PLAN,
               "benchmarks/nest-campaign/gap-owner/study.py": STUDY}
    same(plan, dict(sdk=SDK, nest=version, python=python, numpy=numpy, plan=list(settings()),
                    sources=sources, extension_sha256=p["extension_sha256"]), "G1 inputs")
    for seed, threads in schedule:
        for model in ("precise", "brunel_stdp"):
            record = next(stream)
            row = retained.check_owner(record, version, seed, threads, model)
            spikes = record["arms"]["stepped"]["spikes"]
            # Do not identify a nonzero bit pattern with a positive offset. It can be -0.0.
            offsets = [f64(int(bits, 16)) for reply in spikes for _, _, bits in reply]
            if model == "precise":
                require(all(0 < x < 0.1 for x in offsets), "not strictly between grid points")
            else:
                require(all(x == 0 for x in offsets), "grid model produced an offset")
            yield row, spikes


def settings():
    for i, drive in enumerate(DRIVES):
        for threads in (1, 2):
            yield drive, 20261291 + i, threads


def paths():
    for version in BUILDS:
        yield version + "/plan.json"
        for drive, _, threads in settings():
            case = f"{version}/{drive}-{threads}"
            yield case + "/result.json"
            for arm in (*DIRECT, *OWNERS):
                raw = ["read.bin"] if arm in DIRECT else ["client.ncpt", "history.jsonl"]
                for name in ["solver.log", "setup.json", "receipt.json", *raw]:
                    yield f"{case}/{arm}/{name}"


def check_setup(version, setting, arm, data):
    drive, seed, threads = setting
    connected = arm != "disconnected"
    kernel = dict(local_num_threads=threads, rng_seed=seed, resolution=0.1, use_wfr=True,
                  wfr_comm_interval=1.0, wfr_interpolation_order=3, wfr_tol=0.0001, wfr_max_iterations=30)
    expected = dict(nest=version, model=MODEL, threads_model="openmp", kernel=kernel,
                    total_num_virtual_procs=threads, cell_ids=[1, 2], vp=[0, threads - 1],
                    inputs_pA=[float(drive), 0.0], edges=[[1, 2, 0.5], [2, 1, 0.5]] if connected else [])
    same(data, expected, "simulation settings, cell placement or electrical connection")
    return dict(nest=version, model=MODEL, kernel=kernel, interval_ms=1, ticks=TICKS, cells=2,
                drive_pA=drive, weight=0.5 if connected else 0.0)


def action(seq, config, nonce):
    # Independent inverse of the measured request schedule. One stale tick follows the first read.
    if seq in (2, 3, 4):
        altered = {**config["kernel"], "local_num_threads": 3 - config["kernel"]["local_num_threads"]}
        body = {**config, "kernel": altered} if seq == 2 else config
        return "prepare", dict(opening=nonce, config=body), {2: "body_invalid", 4: "conflict"}.get(seq)
    if seq in (6, 108):
        return "finish", dict(opening=nonce, model=MODEL, tick=TICKS), "conflict" if seq == 6 else None
    invalid = seq in (1, 5, 8, 109)
    tick = (1 if seq == 5 else 0) if invalid or seq == 7 else seq - 8
    return "step", dict(opening=nonce, model=MODEL, tick=tick), "conflict" if invalid else None


def steps(path, config, arm, receipt, log):
    report = ncp.verify_transcript(path)
    require(report.ok and report.chain_ok and report.closed and not report.streams, "G1 recording")
    ((session, state),) = report.sessions.items()
    require(state.complete and state.role == "client", "wrong recording kind")
    frames = ncp.transcript.read(path).records
    require(len(frames) == 222, "extra or missing exchange")
    opening = ncp.decode(frames[1].frame, ncp.HANDSHAKE_BOUND).message["body"]
    nonce = opening["nonce"]
    agreement = dict(application="nest-owner-check", contract=CONTRACT, bound=1048576)
    same(ncp.decode(frames[0].frame, ncp.HANDSHAKE_BOUND).message["body"], agreement, "G1 offer")
    same(opening, dict(agreement, implementation=OWNERS[arm], nonce=nonce, features={}), "G1 identity")
    first_thread = log[0]["thread"]
    require(type(first_thread) is int and first_thread > 0, "thread")
    blob = bytearray()
    expected = []
    for seq in range(1, 110):
        tx, rx = frames[2 * seq : 2 * seq + 2]
        request = ncp.decode(tx.frame, ncp.DEFAULT_BOUND)
        response = ncp.decode(rx.frame, ncp.DEFAULT_BOUND).message
        op, body, decline = action(seq, config, nonce)
        same([request.message[k] for k in ("seq", "op", "body")], [seq, op, body], "wrong operation or tick")
        same([response[k] for k in ("request", "outcome", "code")],
             [request.identity, "declined" if decline else "ok", decline], "verdict")
        if decline:
            continue
        result = dict(response["body"])
        if op == "step":
            for name, dtype in zip(ARRAYS, TYPES, strict=True):
                column = result.pop(name)
                require(type(column) is ncp.Array and column.dtype == dtype and len(column.shape) == 1, "column")
                blob.extend(struct.pack("<I", column.shape[0]))
                blob.extend(column.data)
            for change, phase in enumerate(("start", "return")):
                expected.append(dict(pid=receipt["pid"], thread=first_thread, request=request.identity, seq=seq,
                                     session=session, phase=phase, time_ms=float(body["tick"] + change), **body))
        same(result, body, "receipt body")
    same(log, expected, "start/return history")
    same(receipt, dict(exit=0, pid=receipt["pid"], opening=nonce, session=session,
                       payload=sha256(blob).hexdigest()), "client result")
    return bytes(blob)


def observations(blob, whole):
    # Read little-endian words directly. Keep duplicates. Sorting only removes within-reply reporting order.
    view = memoryview(blob)
    cursor = 0
    events = ([], [])
    for tick in range(1 if whole else TICKS):
        for rows in events:
            columns = []
            for fmt in "IqQ":
                length, = struct.unpack_from("<I", view, cursor)
                require(length <= 2000, "column bound")
                cursor += 4
                columns.append(struct.unpack_from(f"<{length}{fmt}", view, cursor))
                cursor += length * struct.calcsize("<" + fmt)
            for cell, step, bits in zip(*columns, strict=True):
                require(cell in (1, 2) and 0 < step <= 1000 and math.isfinite(f64(bits)), "bad event")
                rows.append((tick, cell, step, bits))
    require(cursor == len(blob) and events[0], "trailing bytes or no spikes")
    expected = [(cell, step) for cell in (1, 2) for step in range(1, 991)]
    require(sorted((c, s) for _, c, s, _ in events[1]) == expected, "wrong meter coverage")
    return tuple(sorted(e) for e in events)


def event_digest(events):
    h = sha256()
    for values, fmt in zip(zip(*events, strict=True), "IIqQ", strict=True):
        raw = struct.pack(f"<{len(events)}{fmt}", *values)
        h.update(struct.pack("<Q", len(raw)))
        h.update(raw)
    return h.hexdigest()


def values(events, cell):
    return [f64(b) for _, b in sorted((s, b) for _, c, s, b in events[1] if c == cell)]


def compare_reads(reference, observation):
    require(reference == observation, "wrong reply, value, event or multiplicity")


def electrical(archive, version, setting, sessions, temp):
    drive, seed, threads = setting
    case = f"{version}/{drive}-{threads}/"
    by_arm, processes = {}, set()
    for arm in (*DIRECT, *OWNERS):
        base = case + arm + "/"
        log = archive.read(base + "solver.log").decode()
        require(not re.search(r"converg|waveform relaxation|wfr_max_iterations", log, re.I), "solver warning")
        config = check_setup(version, setting, arm, parse(archive.read(base + "setup.json")))
        receipt = parse(archive.read(base + "receipt.json"))
        pid = receipt["pid"]
        require(type(pid) is int and pid > 0 and pid not in processes, "shared process")
        processes.add(pid)
        if arm in DIRECT:
            blob = archive.read(base + "read.bin")
            same(receipt, dict(exit=0, payload=sha256(blob).hexdigest(), pid=pid), "direct capture")
        else:
            path = temp / f"{len(sessions)}.ncpt"
            path.write_bytes(archive.read(base + "client.ncpt"))
            history = [parse(line) for line in archive.read(base + "history.jsonl").splitlines()]
            blob = steps(path, config, arm, receipt, history)
            require(receipt["session"] not in sessions, "duplicate session")
            sessions.add(receipt["session"])
        by_arm[arm] = observations(blob, arm == "whole")
    ref = by_arm["stepped"]
    for kind, whole in zip(ref, by_arm["whole"], strict=True):
        require(sorted(e[1:] for e in kind) == [e[1:] for e in whole], "whole vs stepped")
    for arm in OWNERS:
        compare_reads(ref, by_arm[arm])
    change = [abs(v - u) for u, v in zip(values(by_arm["disconnected"], 2), values(ref, 2), strict=True)]
    peak = max(change)
    require(peak > 0, "no change after connecting the cells")
    quiet = TICKS - len({e[0] for e in ref[0]})
    require(quiet > 0, "expected a quiet spike read")
    row = dict(drive_pA=drive, seed=seed, threads=threads, nest=version, spikes=len(ref[0]), voltage=len(ref[1]),
               quiet=quiet, max_change_mV=peak, peak_step=change.index(peak) + 1,
               spike_digest=event_digest(ref[0]), voltage_digest=event_digest(ref[1]))
    same(row, parse(archive.read(case + "result.json")), "G1 results")
    return row, by_arm


def comparison(rows):
    """Secondary check. The sensitivity endpoint was voltage, not the spike-time differences."""
    for row, arms in rows:
        before, after = (arms[a][0] for a in ("disconnected", "stepped"))
        counts = [Counter(c for _, c, _, _ in spikes) for spikes in (before, after)]
        require(counts[0] == counts[1] == Counter({1: row["spikes"]}), "per-cell totals changed")
        require(not {step for _, _, step, _ in before} & {step for _, _, step, _ in after}, "same grid step")
    print(len(rows), "equal per-cell totals, no shared cell-1 spike steps, no cell-2 spikes")


def gap_archive():
    archive = ZipFile(RECORDS / "gaps.zip")
    require(sorted(archive.namelist()) == sorted(paths()), "changed G1 file roster")
    require(all(i.file_size <= 512 * 1024 and not i.is_dir() for i in archive.infolist()), "G1 file size")
    return archive


def summarize(owners):
    for model in ("precise", "brunel_stdp"):
        for threads in (1, 2):
            group = [row for row, _ in owners if (row["model"], row["threads"]) == (model, threads)]
            require(len(group) == 5, "seed count")
            print(model, threads, "threads: reference totals, means and sample SDs")
            for key in ("spikes", "quiet", "voltage"):
                counts = [row[key] for row in group]
                print(key, sum(counts), f"{mean(counts):.1f}", f"{stdev(counts):.3f}")


def verify():
    ids = hashes()
    files = parse((RECORDS / "owners.json").read_bytes())
    require(set(files) == set(BUILDS), "version roster")
    sources = files["3.10.0"]["plan"]["sources"]
    require(sources == files["3.11.0"]["plan"]["sources"], "different paired sources")
    if len(sys.argv) != 1:
        require(sys.argv[1:] == ["--check-sources"], "usage: replay.py [--check-sources]")
        for name, expected in sources.items():
            require(digest(ROOT / name) == expected, f"{name} differs from the measured RC8 source")
        print(len(sources), "paired sources match the measured inputs")
    stream = iter(retained.lines(RECORDS, ids, "owners.jsonl.xz"))
    sessions = set()
    with gap_archive() as archive, tempfile.TemporaryDirectory() as temp:
        for version in BUILDS:
            plan = parse(archive.read(version + "/plan.json"))
            owners = list(owner_rows(files, version, plan, stream))
            totals = Counter({key: sum(r[key] for r, _ in owners) for key in
                              ("spikes", "nonzero_offsets", "voltage", "quiet", "ticks")})
            first = next((i, read[0]) for i, read in enumerate(owners[0][1], 1) if read)
            print(version, len(owners), "paired owner cases", dict(totals), "first precise reply and event", first)
            summarize(owners)
            if version == "3.10.0":
                same(first, [9, [1, 86, "3fa287f17059af40"]], "precise worked example")
                require(len(owners[0][1][8]) == 6, "ninth spike read")
            conditions = [electrical(archive, version, case, sessions, Path(temp)) for case in settings()]
            comparison(conditions)
            rows = [row for row, _ in conditions]
            shifts = [row["max_change_mV"] for row in rows]
            print(version, len(rows), "matched G1 cases", {k: sum(r[k] for r in rows)
                  for k in ("spikes", "quiet", "voltage")}, "max change (mV)", min(shifts), max(shifts))
    require(next(stream, None) is None and len(sessions) == 40, "trial count")


if __name__ == "__main__":
    verify()
