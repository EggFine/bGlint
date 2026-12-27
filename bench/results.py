"""Summarize 0.4 camera errors, resource costs and decisions. Standard library only."""
import argparse
from collections import Counter
import csv
from pathlib import Path
from statistics import mean, median

METHODS = ("fit", "refine", "dual", "one", "auto")
METRICS = ("log_rmse", "delta_log_rmse")


def table(folder, name, fields):
    data = {}
    with (folder/(name+".csv")).open(newline="") as f:
        for row in csv.DictReader(f):
            key = tuple(row[k] for k in fields)
            if key in data:
                raise ValueError(f"Duplicate {key} in {name}.csv")
            data[key] = row
    return data


def load(folder):
    choices = table(folder, "choices", ("material", "method"))
    cameras = table(folder, "cameras", ("material", "track", "method"))
    tracks = {}
    for (name, track, method), row in cameras.items():
        if method != "fit":
            continue
        record = tracks[name, track] = {}
        for m in METHODS:
            selected = choices[name, m]["selected"]
            source = cameras[name, track, selected]
            record[m] = tuple(float(source[k]) for k in METRICS)
    return choices, tracks


def summary(records, method, idx):
    baseline = [r["fit"][idx] for r in records.values()]
    test = [r[method][idx] for r in records.values()]
    gains = {k: 100*(1-x/y) for k, x, y in zip(records, test, baseline) if y}
    worst = min(gains, key=gains.get)
    return (mean(test), 100*(1-mean(test)/mean(baseline)), median(gains.values()),
            sum(x < y for x, y in zip(test, baseline)), sum(x > y for x, y in zip(test, baseline)),
            worst, gains[worst])


def report(choices, records):
    names = sorted({name for name, _ in records})
    print(f"{len(names)} materials, {len(records)} tracks")
    for idx, metric in enumerate(METRICS):
        print(metric, "  mean RMS    drop      median    win / tie / loss    worst")
        for m in METHODS:
            a, b, c, win, loss, key, change = summary(records, m, idx)
            print(f" {m:7}   {a:.8f}  {b:+6.2f}%   {c:+6.2f}%   "
                  f"{win:3} / {len(records)-win-loss:3} / {loss:3}    {change:+6.2f}% {'/'.join(key)}")
    for m in METHODS:
        rows = [choices[n, m] for n in names]
        size = sum(int(row["bytes"]) for row in rows)
        cost = median(float(row["bake_ms"]) for row in rows)
        print(f" {m:7} {size:12,} bytes   {cost:8.1f} ms    {dict(Counter(r['selected'] for r in rows))}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--track", choices=("near", "off", "oblique", "sweep", "legacy"))
    parser.add_argument("--exclude", action="append", default=[], help="Omit a named material")
    args = parser.parse_args()
    choices, tracks = load(args.folder)
    for label in ("0.3 assets", "0.4 validation", "overall"):
        group = {}
        for (name, track), value in tracks.items():
            fresh = choices[name, "fit"]["suite"] == "validation"
            if label != "overall" and fresh != (label == "0.4 validation"):
                continue
            if name in args.exclude or (args.track and args.track != track and
                                       not (args.track == "legacy" and track != "sweep")):
                continue
            group[name, track] = value
        if group:
            print("\n"+label)
            report(choices, group)
