"""Summarize a completed measurement set and verify each automatic selection."""
from argparse import ArgumentParser
import csv
from pathlib import Path
from statistics import fmean, median
import math


METHODS = ("stock", "vmf", "fit", "auto")
EXTRA = {"aerial_asphalt_01", "brown_leather", "brushed_concrete",
         "corrugated_iron", "denmin_fabric_02"}


def index(path, fields):
    data = {}
    with path.open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in fields)
            if key in data:
                raise ValueError(f"Duplicate row {key}")
            data[key] = row
    return data


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check", action="store_true", help="Require the complete published suite")
    args = parser.parse_args()
    costs = index(args.folder / "imports.csv", ("material", "method"))
    scores = index(args.folder / "motion.csv", ("material", "track", "method"))
    names = {n for n, m in costs}
    cases = sorted({(n, t) for n, t, m in scores})
    if args.check:
        expected = EXTRA | {"wood_floor", "blue_metal_plate", "metal_plate",
                            "painted_metal_shutter", "rusty_metal_02"}
        if names != expected or set(cases) != {(n, t) for n in names for t in ("near", "off", "oblique")}:
            raise ValueError("Expected ten 1K assets and three tracks per asset")
    if set(costs) != {(n, m) for n in names for m in METHODS} or \
            set(scores) != {(n, t, m) for n, t in cases for m in METHODS}:
        raise ValueError("Expected one row per method")
    fields = ("log_rmse", "delta_log_rmse")
    for n, t in cases:
        selected = costs[n, "auto"]["selected"]
        if selected not in METHODS[:3]:
            raise ValueError(f"Bad selection for {n}")
        for field in fields:
            if scores[n, t, selected][field] != scores[n, t, "auto"][field]:
                raise ValueError(f"Different auto output for {n}/{t}")
            for m in METHODS:
                v = float(scores[n, t, m][field])
                if not (math.isfinite(v) and v >= 0):
                    raise ValueError("Expected finite nonnegative errors")
    for m in METHODS:
        runs = [costs[n, m] for n in names]
        if any(int(r["bc_bytes"]) != 2796256 or r["warm_texture_hits"] != "2" for r in runs):
            raise ValueError("Unexpected storage size or warm cache miss")
        cold, warm, peak = (median(float(r[k]) for r in runs)
                            for k in ("cold_ms", "warm_ms", "cold_peak_kib_linux"))
        print(f"{m:5}   median cold {cold:8.2f} ms   warm {warm:5.2f} ms   peak {peak/1024:5.2f} MiB")
    for group, subset in (("All", names), ("Second batch", names & EXTRA)):
        if not subset:
            continue
        for key in fields:
            print(group, key)
            data = [[float(scores[n, t, m][key]) for n, t in cases if n in subset] for m in METHODS]
            for m, series in zip(METHODS, data):
                better = sum(x < y for x, y in zip(series, data[0]))
                worse = sum(x > y for x, y in zip(series, data[0]))
                gain = 100*(1 - fmean(series)/fmean(data[0]))
                print(f"  {m:5}   {fmean(series):.7f}   {gain:+6.2f}% lower   {better:2} better   {worse:2} worse")


if __name__ == "__main__":
    main()
