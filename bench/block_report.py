"""Summarize compressed KTX2 track measurements with equal weight per camera."""
from pathlib import Path
from statistics import mean
import csv
import math
import sys


def report(rows):
    for layout in ("bc5-bc7", "bc7"):
        cases = [r for r in rows if r["format"] == layout]
        names = {r["material"] for r in cases}
        labels = {(r["material"], r["track"], r["metric"]) for r in cases}
        if not names or len(labels) != len(cases) or labels != {
                (n, t, k) for n in names for t in ("near", "off", "oblique", "sweep")
                for k in ("motion", "highlight")}:
            raise ValueError("Incomplete or duplicate camera data")
        picks = {(r["material"], r["before"], r["selected"], int(r["feedback"])) for r in cases}
        if len(picks) != len(names):
            raise ValueError("Choice changed between cameras")
        print(layout, len(names), "materials,", sum(a != b for _, a, b, _ in picks),
              "selection changes,", sum(x[-1] for x in picks), "accepted corrections")
        for label in ("highlight", "motion"):
            for baseline in ("vmf", "preselect"):
                a, b = zip(*[(float(r["auto"]), float(r[baseline])) for r in cases if r["metric"] == label])
                if any(not math.isfinite(v) or v <= 0 for v in (*a, *b)):
                    raise ValueError("Cannot compare nonpositive or invalid errors")
                ratios = [x/y for x, y in zip(a, b)]
                print(label, "vs", baseline, f"{1-mean(a)/mean(b):.3%}", "win/tie/loss",
                      sum(r < 1 for r in ratios), ratios.count(1), sum(r > 1 for r in ratios),
                      "worst increase", f"{max(ratios)-1:.3%}")


if __name__ == "__main__":
    with Path(sys.argv[1]).open() as f:
        report(list(csv.DictReader(f)))
