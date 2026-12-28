"""Summarize 0.4 and 0.5 camera errors, resource costs and decisions. Standard library only."""
import argparse
from collections import Counter
import csv
from pathlib import Path
from statistics import mean, median
from math import sqrt

METHODS = ("fit", "refine", "joint", "dual", "one", "auto")


def methods(choices):
    if any(mode == "joint" for _, mode in choices):
        return METHODS
    return tuple(m for m in METHODS if m != "joint")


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
    modes = methods(choices)
    for (name, track, method), row in cameras.items():
        if method != "fit":
            continue
        record = tracks[name, track] = {}
        for m in modes:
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
    modes = methods(choices)
    names = sorted({name for name, _ in records})
    print(f"{len(names)} materials, {len(records)} tracks")
    for idx, metric in enumerate(METRICS):
        print(metric, "  mean RMS    drop      median    win / tie / loss    worst")
        for m in modes:
            a, b, c, win, loss, key, change = summary(records, m, idx)
            print(f" {m:7}   {a:.8f}  {b:+6.2f}%   {c:+6.2f}%   "
                  f"{win:3} / {len(records)-win-loss:3} / {loss:3}    {change:+6.2f}% {'/'.join(key)}")
    for m in modes:
        rows = [choices[n, m] for n in names]
        size = sum(int(row["bytes"]) for row in rows)
        cost = median(float(row["bake_ms"]) for row in rows)
        print(f" {m:7} {size:12,} bytes   {cost:8.1f} ms    {dict(Counter(r['selected'] for r in rows))}")


def shader_summary(folder, tag):
    rows = table(folder, tag, ("material", "method", "lod", "light", "view"))
    count = sum(int(r["samples"]) for r in rows.values())
    rms = sqrt(sum(float(r["rms"])**2*int(r["samples"]) for r in rows.values()) / count)
    worst = max(rows, key=lambda key: float(rows[key]["max_abs"]))
    return count, rms, float(rows[worst]["max_abs"]), worst


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--previous", type=Path, help="Compare auto and one with a previous run")
    parser.add_argument("--track", choices=("near", "off", "oblique", "sweep", "legacy"))
    parser.add_argument("--exclude", action="append", default=[], help="Omit a named material")
    args = parser.parse_args()
    choices, tracks = load(args.folder)
    if args.previous:
        _, prior = load(args.previous)
        common = [k for k in prior if k in tracks and k[0] not in args.exclude and
                  (not args.track or args.track == k[1] or (args.track == "legacy" and k[1] != "sweep"))]
        if not common:
            parser.error("No common tracks")
        if any(tracks[k]["fit"] != prior[k]["fit"] for k in common):
            parser.error("The baseline measurements differ")
        print(f"Comparison with {args.previous} on {len(common)} shared tracks")
        for mode in ("one", "auto"):
            paired = {k: {"fit": prior[k][mode], mode: tracks[k][mode]} for k in common}
            for i, field in enumerate(METRICS):
                _, gain, _, win, loss, worst, change = summary(paired, mode, i)
                print(f" {mode} {field} {gain:+.3f}%   {win} / {len(common)-win-loss} / {loss}"
                      f"   worst {change:+.4f}% {'/'.join(worst)}")
    current = "joint" in methods(choices)
    labels = ("0.4 assets", "0.5 validation", "overall") if current else (
        "0.3 assets", "0.4 validation", "overall")
    for label in labels:
        group = {}
        for (name, track), value in tracks.items():
            fresh = choices[name, "fit"]["suite"] == ("blind" if current else "validation")
            if label != "overall" and fresh != (label == labels[1]):
                continue
            if name in args.exclude or (args.track and args.track != track and
                                       not (args.track == "legacy" and track != "sweep")):
                continue
            group[name, track] = value
        if group:
            print("\n"+label)
            report(choices, group)

    if not args.track and not args.exclude:
        for tag in ("webgl-dot", "webgl"):
            if (args.folder / (tag + ".csv")).is_file():
                count, rms, peak, worst = shader_summary(args.folder, tag)
                print(f"{tag} {count:,} samples   RMS {rms:.7g}   max {peak:.7g}   {'/'.join(worst)}")
