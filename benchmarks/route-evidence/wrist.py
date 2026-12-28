"""Offline only: the east wrist request in one verified CREBAIN route export.

Input order: clipped inhibition, east drive, west drive, request code, journal label.
Use only after checking the run, tick, plan and export convention (PROTOCOL.md).
No reported label is evidence that an action started, completed or should be tried.
"""

from __future__ import annotations

import argparse
import itertools
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from operator import itemgetter

Row = tuple[int, int, int, int, int]
# Indices of values that MAY have changed. A and B deliberately overlap.
GROUPS = ((0, 1), (1, 2), (3,), (4,))


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def command(u: int, v: int) -> int:
    return min(100, 50 - u + 10 * v)


def fold(q: int) -> int:
    return 51 if q == 100 else q % 51


@dataclass(frozen=True)
class Code:
    name: str
    symbols: int
    encode: Callable[[int], int]

    def row(self, u: int, v: int) -> Row:
        q = command(u, v)
        return u, v, v, q, self.encode(q)

    def table(self) -> tuple[Row, ...]:
        return tuple(self.row(u, v) for u in range(51) for v in range(11))

    def dimensions(self) -> tuple[int, ...]:
        return 51, 11, 11, 101, self.symbols


FOLD = Code("cap52", 52, fold)
CODES = (
    Code("none", 1, lambda q: 0),
    Code("sign", 3, lambda q: (q > 50) + (q >= 50)),
    Code("mod51", 51, lambda q: q % 51),
    Code("low6", 64, lambda q: q % 64),
    FOLD,
    Code("full", 101, lambda q: q),
)


def survivors(groups: Iterable[tuple[int, ...]]) -> tuple[frozenset[int], ...]:
    return tuple(frozenset(range(5)).difference(g) for g in groups)


def determines(rows: tuple[Row, ...], columns: frozenset[int]) -> bool:
    """Exact support, not an estimate from observed frequencies."""
    seen: dict[tuple[int, ...], int] = {}
    for row in rows:
        key = tuple(row[i] for i in sorted(columns))
        if seen.setdefault(key, row[3]) != row[3]:
            return False
    return True


def certificate(rows: tuple[Row, ...], groups: Iterable[tuple[int, ...]] = GROUPS) -> bool:
    """Two explanations of the same row agree where both retain a field."""
    kept = survivors(groups)
    require(bool(rows and kept), "empty support or fault family")
    pairs = {a & b for a, b in itertools.combinations_with_replacement(kept, 2)}
    return all(determines(rows, cols) for cols in sorted(pairs, key=sorted))


class Reader:
    """Find all commands consistent with a well-formed projected row.

    A singleton only has meaning under the fixed assumptions in PROTOCOL.md.
    Empty means inconsistent; multiple labels mean ambiguous. Neither is a result.
    """

    def __init__(self, code: Code = FOLD) -> None:
        self.limits = code.dimensions()
        self.lookups = []
        rows = code.table()
        for keep in survivors(GROUPS):
            select = itemgetter(*sorted(keep))
            index: dict[tuple[int, ...], set[int]] = {}
            for row in rows:
                index.setdefault(select(row), set()).add(row[3])
            self.lookups.append((select, index))

    def candidates(self, row: Row) -> set[int]:
        require(
            len(row) == 5
            and all(type(x) is int and 0 <= x < limit for x, limit in zip(row, self.limits, strict=True)),
            "invalid export fields",
        )
        options: set[int] = set()
        for select, table in self.lookups:
            options.update(table.get(select(row), ()))
        return options

    def recover(self, row: Row) -> int:
        options = self.candidates(row)
        require(bool(options), "inconsistent with the selected export model")
        require(len(options) == 1, "ambiguous: retain both alternatives")
        return options.pop()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("row", type=int, metavar="FIELD", nargs=5, help="u v west q cap52")
    args = cli.parse_args()
    try:
        value = Reader().recover(tuple(args.row))
    except ValueError as exc:
        cli.error(str(exc))
    print(f"Offline estimate under R1: requested {(value - 50) / 10:.1f} m/s². Not execution evidence.")
