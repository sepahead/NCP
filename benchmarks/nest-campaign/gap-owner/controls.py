"""Change individual fields after loading the frozen records. The reader must notice each change."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as read


class Controls(unittest.TestCase):
    def test_preserve_every_spike_in_the_original_reply(self):
        ids = read.hashes()
        stream = read.retained.lines(read.RECORDS, ids, "owners.jsonl.xz")
        try:
            first = next(stream)
        finally:
            stream.close()
        args = ("3.10.0", 20261271, 1, "precise")
        read.retained.check_owner(first, *args)
        for arm in read.OWNERS:
            for change in ("cell", "bit", "reply", "duplicate", "quiet", "meter"):
                record = copy.deepcopy(first)
                observed = record["arms"][arm]
                replies = observed["spikes"]
                event = replies[8][0]
                if change == "cell":
                    event[0] += 1
                elif change == "bit":
                    event[2] = f"{int(event[2], 16) ^ 1:016x}"
                elif change == "reply":
                    replies[9].append(replies[8].pop(0))
                elif change == "duplicate":
                    replies[8].append(event)
                elif change == "quiet":
                    self.assertEqual(replies.pop(0), [])
                else:
                    observed["voltage_sizes"][1] -= 1
                with self.subTest(arm=arm, change=change), self.assertRaisesRegex(ValueError, "per-reply"):
                    read.retained.check_owner(record, *args)

    def test_reject_one_direction_and_wrong_placement(self):
        read.hashes()
        with read.gap_archive() as archive:
            original = read.parse(archive.read("3.11.0/230-2/stepped/setup.json"))
        spec = ("3.11.0", (230, 20261295, 2), "stepped")
        read.check_setup(*spec, original)
        for change in ({"edges": original["edges"][:1]}, {"vp": [0, 0]}, {"total_num_virtual_procs": 1},
                       {"kernel": dict(original["kernel"], local_num_threads=1)}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "simulation settings"):
                read.check_setup(*spec, {**original, **change})

    def test_history_belongs_to_the_actual_request(self):
        read.hashes()
        for arm in read.OWNERS:
            prefix = f"3.10.0/170-1/{arm}/"
            with tempfile.TemporaryDirectory() as tmp, read.gap_archive() as archive:
                path = Path(tmp) / "client.ncpt"
                path.write_bytes(archive.read(prefix + "client.ncpt"))
                spec = read.check_setup("3.10.0", (170, 20261291, 1), arm,
                                        read.parse(archive.read(prefix + "setup.json")))
                receipt = read.parse(archive.read(prefix + "receipt.json"))
                history = [read.parse(line) for line in archive.read(prefix + "history.jsonl").splitlines()]
                read.steps(path, spec, arm, receipt, history)
                for change in ({"tick": False}, {"time_ms": 0.0}, {"request": history[2]["request"]},
                               {"pid": -1}, {"thread": 0}, {"phase": "start"}):
                    altered = [history[0], {**history[1], **change}, *history[2:]]
                    with self.subTest(arm=arm, change=change), self.assertRaisesRegex(ValueError, "history"):
                        read.steps(path, spec, arm, receipt, altered)

    def test_keep_voltage_bits_and_their_read_numbers(self):
        read.hashes()
        with read.gap_archive() as archive:
            data = archive.read("3.11.0/230-2/stepped/read.bin")
        spikes, voltage = read.observations(data, False)
        self.assertEqual(len(spikes), 6)
        self.assertEqual(len(voltage), 1980)
        self.assertEqual({c for _, c, _, _ in spikes}, {1})
        for index in range(4):
            row = list(voltage[0])
            row[index] = 2 if index == 1 else row[index] ^ 1
            changed = sorted([tuple(row), *voltage[1:]])
            with self.subTest(index=index):
                self.assertNotEqual(read.event_digest(voltage), read.event_digest(changed))
                with self.assertRaisesRegex(ValueError, "wrong reply"):
                    read.compare_reads((spikes, voltage), (spikes, changed))
        with self.assertRaisesRegex(ValueError, "trailing"):
            read.observations(data + bytes(24), False)


if __name__ == "__main__":
    unittest.main()
