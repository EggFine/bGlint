"""Summarize one row per material, track and metric. Standard library only."""
import csv
from collections import Counter
from pathlib import Path
from statistics import mean
import sys


def compare(path):
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    labels = {row["material"] for row in rows}
    keys = {(r["material"], r["track"], r["metric"]) for r in rows}
    expected = {(m, t, k) for m in labels for t in ("near", "off", "oblique", "sweep")
                for k in ("highlight", "motion")}
    if not labels or keys != expected or len(keys) != len(rows):
        raise ValueError("Incomplete or duplicate measurements")
    for subset in ("previous", "unseen", "all"):
        data = [r for r in rows if subset == "all" or (r["suite"] == "unseen") == (subset == "unseen")]
        if not data:
            continue
        choices = {r["material"]: r["selected"] for r in data}
        if not all(choices[r["material"]] == r["selected"] for r in data):
            raise ValueError("Selection depends on camera")
        print(subset, len(choices), dict(Counter(choices.values())))
        for metric in ("highlight", "motion"):
            pairs = [(float(r["one"]), float(r["vmf"])) for r in data if r["metric"] == metric]
            x, y = zip(*pairs)
            if any(not (0 <= a < 1e5 and 0 < b < 1e5) for a, b in pairs):
                raise ValueError("Invalid or undefined error ratio")
            gain = 1 - mean(x) / mean(y)
            print(metric, f"{gain:.2%}", "win/tie/loss", sum(a < b for a, b in pairs),
                  sum(a == b for a, b in pairs), sum(a > b for a, b in pairs),
                  "loss > 10%", sum(a > b*1.1 for a, b in pairs),
                  "worst", f"{max(a/b - 1 for a,b in pairs):.2%}")


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
