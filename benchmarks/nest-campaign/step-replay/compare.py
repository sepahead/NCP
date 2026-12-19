"""Read the six observations. Match complete events, preserving the reply number."""

from hashlib import sha256
import struct
import numpy as np


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unpack(blob, count):
    # Every reply contains exactly six columns, even when a device is empty.
    cursor = 0
    fields = [[] for _ in range(6)]
    boundaries = [[], []]
    for _ in range(count):
        for j, kind in enumerate(("<u4", "<i8", "<f8") * 2):
            require(cursor + 4 <= len(blob), "truncated size")
            n = struct.unpack_from("<I", blob, cursor)[0]
            cursor += 4
            end = cursor + np.dtype(kind).itemsize * n
            require(end <= len(blob), "truncated data")
            fields[j].append(np.frombuffer(blob, kind, n, cursor))
            cursor = end
            if j % 3 == 0:
                boundaries[j // 3].append(n)
            else:
                require(n == boundaries[j // 3][-1], "different column lengths")
    require(cursor == len(blob), "trailing bytes")
    return [np.concatenate(column) for column in fields], boundaries


def sort_rows(arrays, lengths, with_replies):
    sender, grid, values = arrays
    bits = values.view("<u8")
    keys = [bits, grid, sender]
    if with_replies:
        # Primary key is the reply, then sender, step and all 64 bits.
        keys.append(np.repeat(np.arange(len(lengths), dtype="<u4"), lengths))
    order = np.lexsort(keys)
    return tuple(part[order].tobytes() for part in reversed(keys))


def validate(arrays, bounds, cells):
    for k in (0, 3):
        sender, grid, values = arrays[k:k + 3]
        require(len(sender) > 0, "missing device data")
        require(np.all((1 <= sender) & (sender <= (cells if k == 0 else 20))), "sender")
        require(np.all((1 <= grid) & (grid <= 20000)), "grid")
        require(np.all(np.isfinite(values)), "nonfinite")
        require(sum(bounds[k // 3]) == len(sender), "boundary")
    # The meter at this configuration sees every cell from 1 to 20 once at
    # every index 1..19990. Its final millisecond is unavailable at 2000 ms.
    cell, step = arrays[3:5]
    position = (cell.astype("<i8") - 1) * 19990 + step
    require(len(cell) == 399800 and np.all(step <= 19990)
            and np.array_equal(np.sort(position), np.arange(1, 399801)), "meter grid")


def normalized(arrays, boundaries, replies):
    return [sort_rows(arrays[3*k:3*k+3], boundaries[k], replies) for k in range(2)]


def identity(events):
    h = sha256()
    for part in events:
        h.update(struct.pack("<Q", len(part)))
        h.update(part)
    return h.hexdigest()


def require_match(one, two, kind):
    require(len(one) == len(two) == 2, "modality")
    for left, right, label in zip(one, two, ("spike", "voltage"), strict=True):
        require(left == right, f"{kind} {label} mismatch")


def read(path, replies, cells, report):
    arrays, bounds = unpack(path.read_bytes(), replies)
    validate(arrays, bounds, cells)
    sizes = dict(replies=replies, spikes=len(arrays[0]), vm=len(arrays[3]))
    require(type(report) is dict and report == sizes and all(type(x) is int for x in report.values()),
            "reported totals")
    return arrays, bounds


def evaluate(arms, cells, count):
    whole, stepped = None, None
    status = {}
    for name in ("whole", "stepped", "python", "rust"):
        path, report = arms[name]
        arrays, bounds = read(path, 1 if name == "whole" else count, cells, report)
        if name == "whole":
            whole = normalized(arrays, bounds, False)
            status["reference"] = dict(spikes=len(arrays[0]), vm=len(arrays[3]),
                                       offset_bits_nonzero=int(np.count_nonzero(arrays[2].view("<u8"))),
                                       spike_digest=identity(whole[0]), voltage_digest=identity(whole[1]))
        elif name == "stepped":
            require_match(whole, normalized(arrays, bounds, False), name)
            stepped = normalized(arrays, bounds, True)
            status["boundaries"] = dict(replies=count, quiet=bounds[0].count(0), peak=max(bounds[0]),
                                        spike_digest=identity(stepped[0]), voltage_digest=identity(stepped[1]))
        else:
            delivered = normalized(arrays, bounds, True)
            require_match(stepped, delivered, name)
            status[name] = dict(replies=count, spike_digest=identity(delivered[0]),
                                voltage_digest=identity(delivered[1]))
    return status


def controls():
    checked = []
    def rejects(label, reason, action):
        try:
            action()
        except ValueError as exc:
            if str(exc) != reason:
                raise
            checked.append(label)
            return
        raise RuntimeError("missed " + label)

    def chunk(row):
        return struct.pack("<I", len(row)) + row.tobytes()

    def reply(sender, grid, offsets, voltage):
        return [np.asarray(v, dtype=d) for v, d in zip(
            (sender, grid, offsets, sender, grid, voltage), ("<u4", "<i8", "<f8") * 2, strict=True)]

    a = reply([1, 2], [1, 1], [0.0, .05], [0.0, -70.])
    b = reply([1], [2], [.01], [-66.])
    raw = b"".join(chunk(item) for item in a + b)
    reference = unpack(raw, 2)
    require(normalized(*reference, True) == normalized(
        *unpack(b"".join(chunk(v[::-1].copy()) for v in a + b), 2), True), "reordering")
    for index, value, name in ((0, 2, "wrong cell"), (1, 3, "wrong step"), (2, -0., "signed zero"),
                               (2, 5e-324, "offset one bit"), (5, 5e-324, "voltage one bit")):
        wrong = [v.copy() for v in a + b]
        wrong[index][0] = value
        kind = "voltage" if index == 5 else "spike"
        rejects(name, "host " + kind + " mismatch", lambda: require_match(
            normalized(*reference, True),
            normalized(*unpack(b"".join(chunk(v) for v in wrong), 2), True), "host"))
    for name, sizes, indices in (("loss", [1, 1], [0, 2]), ("duplicate", [3, 1], [0, 1, 1, 2]),
                                 ("moved", [1, 2], [0, 1, 2])):
        for j, kind in enumerate(("spike", "voltage")):
            arrays, bounds = unpack(raw, 2)
            bounds[j] = sizes
            for k in range(3*j, 3*j+3):
                arrays[k] = arrays[k][indices]
            if name == "moved":
                require_match(normalized(*reference, False), normalized(arrays, bounds, False), "total")
            rejects(name + " " + kind, "host " + kind + " mismatch", lambda: require_match(
                normalized(*reference, True), normalized(arrays, bounds, True), "host"))
    for index, value, reason in ((0, 999, "sender"), (1, 0, "grid"), (2, np.inf, "nonfinite"),
                                 (5, np.nan, "nonfinite")):
        arrays, bounds = unpack(raw, 2)
        arrays[index][0] = value
        rejects(f"{reason} {index}", reason, lambda: validate(arrays, bounds, 20))
    rejects("short meter", "meter grid", lambda: validate(*reference, 20))
    rejects("empty devices", "missing device data", lambda: validate(*unpack(bytes(24), 1), 20))
    rejects("empty stream", "truncated size", lambda: unpack(b"", 2))
    rejects("truncated", "truncated data", lambda: unpack(raw[:-1], 2))
    rejects("extra", "trailing bytes", lambda: unpack(raw + b"0", 2))
    rejects("length", "different column lengths", lambda: unpack(raw[:12] + bytes(4), 1))
    require(len(checked) == len(set(checked)) == 21, "control roster")
    return checked


if __name__ == "__main__":
    print(controls())
