"""Verify the predeclared decision and detect mismatched or missing controls."""

import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import sweep_decision as study

folder = study.DOCS / "v214"


def mutation(file, edit):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for source in folder.glob("*.csv"):
            shutil.copyfile(source, root / source.name)
        rows = study.read(root, file)
        edit(rows)
        with (root / file).open("w", newline="") as f:
            w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        try:
            study.assess(root)
        except (ValueError, KeyError):
            return
        raise AssertionError("Changed record was accepted: " + file)


def main():
    result = study.assess(folder)
    assert result == json.loads((folder / "decision.json").read_bytes())
    assert sum(result["historical_failures"].values()) == 15
    mutation("directions.csv", lambda rows: rows.pop())
    mutation("sweeps.csv", lambda rows: rows.append(rows[0]))
    mutation("sweeps.csv", lambda rows: rows[0].update(mean_only_h=1))
    mutation("explicit.csv", lambda rows: rows[0].update(reference_max=0.000101))
    mutation("intervals.csv", lambda rows: rows[0].update(angle_b=90))
    mutation("intervals.csv", lambda rows: rows.pop(-3))
    print("Verified fixed-angle controls and decision", result["matched"])


if __name__ == "__main__":
    main()
