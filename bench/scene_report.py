"""Validate and summarize the 0.8 mesh measurements. Positive changes are reductions."""
import argparse
import csv
from math import isfinite
from pathlib import Path


def load(path):
    common = {("bottle", 1, 32), ("plane", 4, 32), ("plane", 4, -148)}
    extra = {("ring", 1, 32), ("plane", 1, 32), ("plane", 1, -148)}
    expected = {(name, fmt, *case)
                for name in ("coast_sand_05", "cracked_concrete_wall", "rocks_ground_01")
                for fmt in ("rgba8", "bc7", "bc5-bc7")
                for case in (common | extra if fmt == "rgba8" else common)}
    data, baselines, coverage, decisions = {}, {}, {}, {}
    with path.open(newline="", encoding="utf-8") as source:
        for row in csv.DictReader(source):
            mesh, name, fmt = row["mesh"], row["material"], row["format"]
            af, light = int(row["af"]), int(row["light"])
            key = (name, fmt, mesh, af, light)
            if key in data or key not in expected:
                raise ValueError(f"Unexpected or duplicate case {key}")
            count = int(row["covered"]), int(row["overlap"])
            if not 0 < count[1] < count[0] <= 12*192*108 or count != coverage.setdefault(mesh, count):
                raise ValueError(f"Coverage changed for {key}")
            method = row["selected"]
            if (method not in {"vmf", "box", "fit", "refine", "joint"} or
                    decisions.setdefault((name, fmt), method) != method):
                raise ValueError(f"Unexpected selection for {key}")
            values = tuple(float(row[k]) for k in ("vmf_log", "auto_log", "vmf_delta", "auto_delta"))
            if not all(isfinite(x) and x >= 0 for x in values) or min(values[::2]) <= 0:
                raise ValueError(f"Invalid measurements for {key}")
            if values[::2] != baselines.setdefault((name, mesh, af, light), values[::2]):
                raise ValueError(f"Uncompressed vMF changed for {key}")
            data[key] = values
    if data.keys() != expected:
        raise ValueError(f"Missing cases {expected - data.keys()}")
    return data


def describe(label, rows):
    sums = [sum(column) for column in zip(*rows)]
    gain = [100 * (1 - sums[i+1] / sums[i]) for i in (0, 2)]
    wins = sum(row[1] < row[0] for row in rows)
    losses = sum(row[1] > row[0] for row in rows)
    print(f"{label:<24} {len(rows):2d}  {gain[0]:+7.2f}%  {gain[1]:+7.2f}%   {wins}/{len(rows)-wins-losses}/{losses}")


def report(data):
    print("vs uncompressed vMF       N       log     delta   better/equal/worse (log)")
    for fmt in ("rgba8", "bc7", "bc5-bc7"):
        rows = {(mesh, af, light, name): v for (name, form, mesh, af, light), v in data.items()
                if form == fmt}
        for case in sorted({key[:3] for key in rows}):
            describe(f"{fmt} {case[0]} {case[1]}x {case[2]}", [v for k, v in rows.items() if k[:3] == case])
        describe(fmt + " matched subset", [v for k, v in rows.items() if k[0] == "bottle" or k[1] == 4])
        if fmt == "rgba8":
            describe("rgba8 all", list(rows.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    report(load(parser.parse_args().csv))
