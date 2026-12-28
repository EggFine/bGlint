"""Reconstruct all four policies, resampling entire held-out materials."""

import csv
import json
import math
from pathlib import Path
import random
import sys

from prospective import NAMES, PATHS


def read(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def report(root):
    rows = read(root / "paths.csv")
    votes = read(root / "choices.csv")
    if [v["material"] for v in votes] != NAMES or len(NAMES) != 12:
        raise ValueError("Cohort mismatch")
    choices = {v["material"]: v for v in votes}
    expected = [
        (n, m, str(a), str(l or "reverse"), "64") for n in NAMES for m, a, l in PATHS
    ]
    if [
        (r["material"], r["mesh"], r["af"], r["light"], r["samples"]) for r in rows
    ] != expected:
        raise ValueError("Incomplete or reordered matrix")

    def value(row, method, metric):
        vote = "False" if method == "auto" else choices[row["material"]][method]
        if vote not in ("True", "False"):
            raise ValueError("Invalid decision")
        v = float(row[("test_" if vote == "True" else "auto_") + metric])
        if not math.isfinite(v) or v <= 0:
            raise ValueError("Invalid measurement")
        return v

    def gain(a, b):
        return 100 * (1 - a / b)

    rng = random.Random(202622)
    draws = [rng.choices(range(12), k=12) for _ in range(10000)]
    summary = {}
    for method in ("auto", "guarded", "fixed", "supplemental"):
        out = summary[method] = {"radial": sum(v.get(method) == "True" for v in votes)}
        passed = True
        for metric in ("log", "delta"):
            scores = [value(r, method, metric) for r in rows]
            diffs = [
                100 * (s / value(r, "auto", metric) - 1) for s, r in zip(scores, rows)
            ]
            i = diffs.index(max(diffs))
            r = rows[i]
            key = f"{r['material']}-{r['mesh']}-af{r['af']}-light{r['light'] if r['light'] != 'reverse' else 'None'}"
            dest = out[metric] = {
                "max_loss_vs_auto": max(0, max(diffs)),
                "worst": key,
                "worse": sum(x > 1e-9 for x in diffs),
                "over_1pct": sum(x > 1 for x in diffs),
            }
            if dest["over_1pct"]:
                passed = False

            def blocks(seq):
                return [sum(seq[k : k + 10]) for k in range(0, len(seq), 10)]

            a = blocks(scores)
            for baseline in ("auto", "guarded"):
                b = blocks([value(r, baseline, metric) for r in rows])
                ci = sorted(
                    gain(sum(a[k] for k in draw), sum(b[k] for k in draw))
                    for draw in draws
                )
                dest["vs_" + baseline] = dict(
                    pooled=gain(sum(a), sum(b)),
                    equal_material=sum(gain(x, y) for x, y in zip(a, b)) / len(b),
                    ci95=[ci[249], ci[9749]],
                )
            if dest["vs_guarded"]["pooled"] < (1 if metric == "log" else 0):
                passed = False
        out["passed"] = passed
    return summary


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), indent=2, allow_nan=False))
