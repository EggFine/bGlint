"""Compare saved single and dual camera scores using the Python standard library."""
import argparse
import csv
import math
from pathlib import Path
from statistics import mean, median

METRICS = ("log_rmse", "delta_log_rmse")
METHODS = ("box", "fit", "dual")


def load(folder):
    pairs = {}
    with (folder / "standalone.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            key = row.get("suite", "run"), row["material"], row["track"]
            result = pairs.setdefault(key, {})
            method = row["method"]
            values = tuple(float(row[col]) for col in METRICS)
            if method in result or not all(math.isfinite(x) and x >= 0 for x in values):
                raise ValueError(f"Duplicate or invalid scores for {key} {method}")
            result[method] = values
    if not pairs or any(set(row) != set(METHODS) for row in pairs.values()):
        raise ValueError("Need one score per method for every track")
    return pairs


def aggregate(pairs, index):
    box, fit, dual = [mean(row[m][index] for row in pairs.values()) for m in METHODS]
    if fit <= 0:
        raise ValueError("Relative change requires nonzero mean fit error")
    gains = {key: 100*(1-row["dual"][index]/row["fit"][index])
             for key, row in pairs.items() if row["fit"][index] > 0}
    wins = sum(row["dual"][index] < row["fit"][index] for row in pairs.values())
    losses = sum(row["dual"][index] > row["fit"][index] for row in pairs.values())
    return box, fit, dual, 100*(1-dual/fit), wins, losses, gains


def report(pairs):
    print(f"\n{len(pairs)} tracks     box         fit         dual      mean drop     wins / losses")
    for i, metric in enumerate(METRICS):
        b, f, d, gain, wins, losses, gains = aggregate(pairs, i)
        print(f"{metric:15} {b:.8f}  {f:.8f}  {d:.8f}  {gain:+7.2f}%       {wins} / {losses}")
        low, high = min(gains, key=gains.get), max(gains, key=gains.get)
        print(f"  Per-track relative drop ({len(gains)} nonzero baselines)   "
              f"median {median(gains.values()):+.2f}%   "
              f"worst {'/'.join(low)} {gains[low]:+.2f}%   best {'/'.join(high)} {gains[high]:+.2f}%")
        materials = sorted({key[1] for key in pairs})
        if len(materials) > 1:
            drops = {m: aggregate({k: v for k, v in pairs.items() if k[1] != m}, i)[3]
                     for m in materials}
            lo, hi = min(drops, key=drops.get), max(drops, key=drops.get)
            print(f"  Leave one material out   {drops[lo]:+.2f}% without {lo}"
                  f" to {drops[hi]:+.2f}% without {hi}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    scores = load(args.folder)
    suites = sorted({key[0] for key in scores})
    if len(suites) > 1:
        for suite in suites:
            print(suite)
            report({k: v for k, v in scores.items() if k[0] == suite})
    print("Overall")
    report(scores)
    with (args.folder / "bakes.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    for mode in METHODS:
        bakes = [r for r in rows if r["method"] == mode]
        split = sum(int(r["split_texels"]) for r in bakes)
        total = sum(int(r["filtered_texels"]) for r in bakes)
        ms = median(float(r["bake_ms"]) for r in bakes)
        print(f"{mode:5}   median {ms:8.2f} ms   split {100*split/total:5.2f}%"
              f"   {int(bakes[0]['bytes']):,} bytes per 1K file")
