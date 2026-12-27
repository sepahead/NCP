"""Secondary MUSIC readback. See ACTIVITY.md for attribution and units."""

from pathlib import Path
from statistics import mean, stdev
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import music_link as music
import retained
from music_link import CELLS, DURATION, events, require, trains


def occupied(counts):
    return {(channel, (step - 1) // 10) for channel, step in counts}


def masks(counts):
    # Recount with one integer mask per channel, independently of the set difference.
    channels = [0] * CELLS
    for channel, step in counts:
        end_ms = (step + 9) // 10
        channels[channel] |= 1 << (end_ms - 1)
    return channels


def bins(local, remote):
    left, right = occupied(local), occupied(remote)
    false_alarms, misses = len(right - left), len(left - right)
    both = len(left & right)
    quiet = CELLS * DURATION - len(left | right)
    pairs = list(zip(masks(local), masks(remote), strict=True))
    require(sum((a & b).bit_count() for a, b in pairs) == both
            and sum((a & ~b).bit_count() for a, b in pairs) == misses
            and sum((b & ~a).bit_count() for a, b in pairs) == false_alarms
            and quiet + both + misses + false_alarms == CELLS * DURATION, "activity table")
    return dict(quiet=quiet, both=both, false_alarms=false_alarms, misses=misses,
                collapsed_local=local.total() - len(left), collapsed_remote=remote.total() - len(right))


def labels(left, right):
    require(len(set(left)) == len(left), "the distinct-reference argument does not apply")
    return sum(x == y for x, y in zip(left, right, strict=True)), len(set(right))


def controls():
    require(labels([1, 2], [2, 1]) == (0, 2), "permutation cannot restore literal identity")
    require(labels([1, 2], [2, 2]) == (1, 1), "repeated train")
    low, edge, high = (events([[0, step]], scale=1) for step in (.1, 1., 1.1))
    double = events([[0, 1.], [0, 1.]], scale=1)
    require(occupied(low) == occupied(edge) == occupied(double) == {(0, 0)}, "right-closed bin")
    require(occupied(high) == {(0, 1)}, "next bin")
    require((double - low).total() == 2 and (low - double).total() == 1, "raw event counts")
    require(bins(low, double) == dict(quiet=CELLS * DURATION - 1, both=1, misses=0, false_alarms=0,
                                      collapsed_local=0, collapsed_remote=1), "hidden duplicate")


def analyze(root):
    controls()
    retained.check(root)
    manifest = music.read(root / "manifest.json")
    groups = {(threads, arm): [] for threads in (1, 2) for arm in music.ARMS}
    for files in retained.lines(root, manifest["records"], "music.jsonl.xz"):
        data = files["recorded.json"]
        local = events(zip(data["senders"], data["times"], strict=True), data["first"], 1)
        for arm in music.ARMS:
            remote = events(files[arm + ".json"])
            fixed, best = labels(trains(local), trains(remote))
            raw = files["comparison.json"][arm]
            require(fixed == raw["exact"] and best == raw["distinct"], "train recount")
            values = bins(local, remote)
            active = values["misses"] + values["both"]
            inactive = values["false_alarms"] + values["quiet"]
            require(active > 0 and inactive > 0, "need both classes")
            row = dict(**values, fixed=fixed, best_labels=best, missing=raw["missing"], extra=raw["extra"],
                       miss_fraction=values["misses"] / active, false_alarm_fraction=values["false_alarms"] / inactive)
            group = data["case"]["threads"], arm
            groups[group].append(row)
            print(data["case"]["seed"], *group, music.exact(row))
    for group, rows in groups.items():
        require(len(rows) == 5, "seed count")
        print(*group, "n=5, mean and sample SD", music.exact({
            key: [mean(r[key] for r in rows), stdev(r[key] for r in rows)] for key in rows[0]
        }))


if __name__ == "__main__":
    analyze(HERE / "records")
