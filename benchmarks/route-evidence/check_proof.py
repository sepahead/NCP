"""Fresh Lean replay of R1, separate from the NCP wire and profile proof inventory."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROOF = "31d0774831364b8dcbea081936eaf1f1a0f80e7e9270679624461e2bb2370cbf"
NAMES = ("clipInOrder", "criterion", "fitsSixBits", "recoverFold", "necessary", "truncationFails")
# True and false statements share the same imports, syntax, definitions and evaluator.
PAIRS = (
    ("q ⟨14, 0⟩ % 64 = q ⟨14, 7⟩ % 64", "q ⟨14, 0⟩ % 64 ≠ q ⟨14, 7⟩ % 64"),
    ("fold (q ⟨1, 0⟩) ≠ fold (q ⟨1, 6⟩)", "q ⟨1, 0⟩ % 51 ≠ q ⟨1, 6⟩ % 51"),
    ("fold 0 = fold 51", "fold 0 ≠ fold 51"),
    ("level 50 5 = 50", "level 50 5 = min 100 (50 + 10 * 5 - 10 * 9)"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ncp", type=Path, default=HERE.parents[1])
    formal = parser.parse_args().ncp.resolve(strict=True) / "formal"
    sys.path.insert(0, str(formal))
    from check_formal import REVISION, compile_module, reports, require, run

    source = (HERE / "Wrist.lean").read_bytes()
    require(hashlib.sha256(source).hexdigest() == PROOF, "unreviewed proof source")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "lean-toolchain").write_bytes((formal / "lean-toolchain").read_bytes())
        version = run(folder, ["lean", "--version"], output=None).decode("ascii")
        require(
            bool(
                re.fullmatch(
                    r"Lean \(version 4\.35\.0, [^,\n]+, commit " + REVISION + r", Release\)\n", version
                )
            ),
            version,
        )
        (folder / "Wrist.lean").write_bytes(source)
        flags = ["lean", "-DwarningAsError=true"]
        output = run(folder, [*flags, "-o", "Wrist.olean", "Wrist.lean"], output=None)
        reports(output, ["Wrist." + name for name in NAMES])
        run(
            folder,
            ["leanchecker", "--fresh", "--verbose", "Wrist"],
            output=b"replaying Wrist with --fresh\n",
        )
        print(output.decode(), end="")
        for i, name in enumerate(("Positive", "Negative")):
            text = "import Wrist\nopen Wrist\n" + "".join(
                f"example : {pair[i]} := by decide\n" for pair in PAIRS
            )
            (folder / f"{name}.lean").write_text(text, encoding="utf-8")
        compile_module(folder, "Positive")
        run(
            folder,
            ["leanchecker", "--fresh", "--verbose", "Positive"],
            output=b"replaying Positive with --fresh\n",
        )
        rejected = run(folder, [*flags, "Negative.lean"], 1, None).decode()
        lines = re.findall(
            r"^Negative\.lean:(\d+):\d+: error: Tactic `decide` proved that the proposition",
            rejected,
            re.MULTILINE,
        )
        require(
            list(map(int, lines)) == [3, 4, 5, 6]
            and rejected.count("error:") == len(PAIRS)
            and rejected.count("is false\n") == len(PAIRS),
            f"unexpected error: {rejected}",
        )
    print("R1: six axiom reports, fresh replay, four positive and four false statements checked")


if __name__ == "__main__":
    main()
