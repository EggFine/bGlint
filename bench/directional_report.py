"""Validate and summarize the 0.9 directional runs. No third-party dependencies."""
import argparse
import csv
import math
from pathlib import Path

from directional import FIELDS, ORIGINAL, SWEEP, TRACKS, names


def read(path, sweep, decisions, coverage):
    expected = {(mat, mesh, af, light, 64) for mat in names()
                for mesh, af, light in (SWEEP if sweep else TRACKS)}
    if not sweep:
        expected.update((mat, "plane", af, 32, 256) for mat in names() for af in (1, 4))
    rows = {}
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames) != FIELDS:
            raise ValueError("Unexpected columns")
        for row in reader:
            mat, mesh = row["material"], row["mesh"]
            key = mat, mesh, int(row["af"]), int(row["light"]), int(row["samples"])
            if key in rows or key not in expected:
                raise ValueError(f"Unexpected or repeated case {key}")
            if row["suite"] != ("original" if mat in ORIGINAL else "new"):
                raise ValueError(f"Wrong suite {key}")
            counts = int(row["covered"]), int(row["overlap"])
            if counts != coverage.setdefault(mesh, counts) or not 0 < counts[1] < counts[0] <= 12*192*108:
                raise ValueError(f"Inconsistent mesh coverage {key}")
            method = row["peak"]
            if method != decisions.setdefault(mat, method) or method not in ("fit", "box", "refine", "joint", "vmf"):
                raise ValueError(f"Invalid or changed peak source {key}")
            scores = {name: float(row[name]) for name in FIELDS[-6:]}
            if not all(math.isfinite(x) and x > 0 for x in scores.values()):
                raise ValueError(f"Invalid score {key}")
            if method == "vmf" and any(scores["vmf_"+k] != scores["auto_"+k] for k in ("log", "delta")):
                raise ValueError(f"vMF selected with different measurements {key}")
            rows[key] = scores
    if rows.keys() != expected:
        raise ValueError(f"Incomplete data {expected - rows.keys()}")
    return rows


def check_legacy(rows, legacy):
    n = 0
    with legacy.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["format"] == "rgba8":
                key = row["material"], row["mesh"], int(row["af"]), int(row["light"]), 64
                if any(float(row[k]) != rows[key][k] for k in ("vmf_log", "auto_log", "vmf_delta", "auto_delta")):
                    raise ValueError(f"0.8 reference changed at {key}")
                n += 1
    if n != 18:
        raise ValueError("Expected the original 18 uncompressed cases")


def describe(label, rows):
    def gain(metric):
        num = sum(v["directional_"+metric] for v in rows.values())
        den = sum(v[base+"_"+metric] for v in rows.values())
        return 100 * (1 - num / den)
    for base in ("auto", "vmf"):
        changes = {key: 100*(v["directional_log"] / v[base+"_log"]-1) for key, v in rows.items()}
        worst = max(changes, key=changes.get)
        w = sum(x < 0 for x in changes.values())
        l = sum(x > 0 for x in changes.values())
        print(f"{label:<19} {base:4} {len(rows):3} {gain('log'):+7.2f}% {gain('delta'):+7.2f}%  "
              f"{w}/{len(rows)-w-l}/{l}  {changes[worst]:+6.2f}%  {' '.join(map(str, worst))}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, help="contains angles.csv and sweep.csv")
    p.add_argument("--legacy", type=Path, help="optional check against docs/v08/scene.csv on the original renderer")
    args = p.parse_args()
    decisions, coverage = {}, {}
    rows = read(args.folder / "angles.csv", False, decisions, coverage)
    sweep = read(args.folder / "sweep.csv", True, decisions, coverage)
    if args.legacy:
        check_legacy(rows, args.legacy)
    print("series              base   N  log gain  motion   better/tie/worse  max log change & case")
    for suite in ("original", "new", "all"):
        group = {k:v for k, v in rows.items() if suite == "all" or (k[0] in ORIGINAL) == (suite == "original")}
        standard = {k:v for k, v in group.items() if k[4] == 64}
        for label, subset in [
            ("grazing", {k:v for k, v in standard.items() if k[1] == "plane" and k[3] == 32}),
            ("dense", {k:v for k, v in group.items() if k[4] == 256}),
            ("other", {k:v for k, v in standard.items() if k[1] != "plane" or k[3] != 32}),
            ("standard", standard)
        ]:
            describe(suite+" "+label, subset)
    for _, _, light in SWEEP:
        describe(f"light {light}", {k:v for k, v in sweep.items() if k[3] == light})
    describe("angle sweep", sweep)


if __name__ == "__main__":
    main()
