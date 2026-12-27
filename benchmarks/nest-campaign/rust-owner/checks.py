"""An exact ledger, raw request/response reader and independent device checks."""

from hashlib import sha256
import io
import json
import struct
import sys

from worker import CELLS, CONTRACT, HERE, MODELS, TICKS, exact, ncp, networks7, np, require

sys.path.insert(0, str(HERE.parent / "step-replay"))
import compare


def decode(text):
    def unique(pairs):
        value = dict(pairs)
        require(len(value) == len(pairs), "duplicate key")
        return value

    data = json.loads(text, object_pairs_hook=unique)
    exact(data)  # rejects nonfinite numbers, including overflow
    return data


def requests(spec, opening):
    """(Operation, exact body, expected decline code or None). Excludes open and close."""
    prepare = dict(opening=opening, config=spec)
    first = dict(opening=opening, model=spec["model"], tick=0)
    last = dict(first, tick=TICKS)
    yield "step", first, "conflict"
    yield "prepare", dict(prepare, config=dict(spec, seed=0)), "body_invalid"
    yield "prepare", prepare, None
    yield "prepare", prepare, "conflict"
    yield "finish", last, "conflict"
    other = MODELS[1 - MODELS.index(spec["model"])]
    wrong = ("0" if opening[0] != "0" else "1") + opening[1:]
    for change in (dict(tick=False), dict(tick=0.0), dict(tick=-1), dict(model=other),
                   dict(opening=wrong), dict(extra=1)):
        yield "step", dict(first, **change), "body_invalid"
    yield "step", dict(first, tick=1), "conflict"
    for tick in range(TICKS):
        yield "step", dict(first, tick=tick), None
        if tick == 0:
            yield "step", first, "conflict"
    yield "step", last, "body_invalid"
    yield "step", first, "conflict"
    yield "finish", last, None
    yield "step", first, "conflict"
    yield "finish", last, "conflict"


def serialize(reply, body):
    fields = {name for name, _, _ in networks7.ARRAYS}
    require(type(reply) is dict and set(reply) == set(body) | fields, "response fields")
    require(exact({k: reply[k] for k in body}) == exact(body), "response identity")
    chunks = []
    for name, dtype, _ in networks7.ARRAYS:
        value = reply[name]
        require(type(value) is ncp.Array and value.dtype == dtype and len(value.shape) == 1, "wire type")
        chunks.extend([struct.pack("<I", value.shape[0]), value.data])
    return b"".join(chunks)


def check_history(observed, expected, pid):
    require(len(observed) == len(expected) == 2 * TICKS, "history length")
    thread = observed[0]["thread"]
    require(type(thread) is int and thread > 0 and type(pid) is int and pid > 0, "owner identity")
    for got, wanted in zip(observed, expected, strict=True):
        require(exact(got) == exact(dict(wanted, thread=thread, pid=pid)), "execution history")


def coupled(folder, spec, receipt):
    path = folder / "client.ncpt"
    report = ncp.verify_transcript(path)
    require(report.ok and report.closed and report.chain_ok and len(report.sessions) == 1, "transcript")
    session, state = next(iter(report.sessions.items()))
    require(state.complete and state.role == "client" and not report.streams, "session")
    records = ncp.transcript.read(path).records
    opening = ncp.decode(records[1].frame, ncp.HANDSHAKE_BOUND).message["body"]["nonce"]
    tasks = list(requests(spec, opening))
    require(len(records) == 2 * (len(tasks) + 2), "frame count")
    require(ncp.decode(records[0].frame, ncp.HANDSHAKE_BOUND).message["body"]["contract"] == CONTRACT.identity,
            "wrong contract")
    expected, output = [], io.BytesIO()
    for seq, (op, body, decline) in enumerate(tasks, 1):
        tx, rx = records[2 * seq:2 * seq + 2]
        require((tx.kind, rx.kind) == (ncp.transcript.SENT, ncp.transcript.RECEIVED), "frame directions")
        req = ncp.decode(tx.frame, ncp.DEFAULT_BOUND)
        res = ncp.decode(rx.frame, ncp.DEFAULT_BOUND).message
        require(req.message["seq"] == seq and req.message["op"] == op and exact(req.message["body"]) == exact(body)
                and res["request"] == req.identity, "request schedule")
        require(res["outcome"] == ("declined" if decline else "ok") and res["code"] == decline, "verdict")
        if decline:
            continue
        if op != "step":
            require(exact(res["body"]) == exact(body), "control receipt")
            continue
        output.write(serialize(res["body"], body))
        for phase, shift in (("start", 0), ("return", 1)):
            expected.append(dict(phase=phase, tick=body["tick"], time_ms=float(body["tick"] + shift),
                                 model=spec["model"], opening=opening, session=session, seq=seq, request=req.identity))
    history = [decode(line) for line in (folder / "history.jsonl").read_text().splitlines()]
    check_history(history, expected, receipt["pid"])
    raw = output.getvalue()
    require(exact(receipt) == exact(dict(pid=receipt["pid"], session=session, opening=opening,
                                        payload=sha256(raw).hexdigest(), exit=0)), "client receipt")
    return raw


def devices(blob, count):
    arrays, bounds = compare.unpack(blob, count)
    for k in (0, 3):
        cells, steps, numbers = arrays[k:k + 3]
        require(len(cells) and np.all((1 <= cells) & (cells <= CELLS)), "sender range")
        require(np.all((1 <= steps) & (steps <= 10 * TICKS)), "grid range")
        require(np.isfinite(numbers).all(), "nonfinite")
    # The final millisecond has not reached the meter at the last read.
    end = 10 * (TICKS - 1)
    slots = (arrays[3].astype("<i8") - 1) * end + arrays[4]
    require(np.all(arrays[4] <= end) and np.array_equal(np.sort(slots), np.arange(1, CELLS * end + 1)),
            "meter coverage")
    return arrays, bounds


def evaluate(folder, spec, receipts):
    whole = devices((folder / "whole.bin").read_bytes(), 1)
    stepped = devices((folder / "stepped.bin").read_bytes(), TICKS)
    compare.require_match(compare.normalized(*whole, False), compare.normalized(*stepped, False), "whole")
    reference = compare.normalized(*stepped, True)
    arrays, bounds = stepped
    offsets = int(np.count_nonzero(arrays[2].view("<u8")))
    require(spec["model"] != "precise" or offsets > 0, "precise spike offsets")
    require(0 in bounds[0], "no quiet spike read")
    for arm in ("python", "rust"):
        raw = coupled(folder / arm, spec, receipts[arm][spec["model"]])
        candidate = compare.normalized(*devices(raw, TICKS), True)
        compare.require_match(reference, candidate, arm)
    return dict(**spec, spikes=len(arrays[0]), voltage=len(arrays[3]), quiet=bounds[0].count(0),
                nonzero_offsets=offsets, spike_digest=compare.identity(reference[0]),
                voltage_digest=compare.identity(reference[1]))
