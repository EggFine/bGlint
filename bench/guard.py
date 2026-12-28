"""Reproduce the single-layer vs box/vMF comparison on the original and unseen sets."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np

from quality import SUITES, TRACK_NAMES, TRACKS, assets, read, sweep, measure

HEADER = ("suite", "material", "track", "selected", "metric", "box", "vmf", "one")


def evaluate(task):
    args, suite, name = task
    dst = args.folder / name
    dst.mkdir(parents=True, exist_ok=True)
    chains = []
    for method in ("box", "vmf", "one"):
        target = dst / (method + ".ktx2")
        if args.cli:
            flags = ["auto", "--max-layers", "1"] if method == "one" else [method]
            raw = subprocess.check_output([args.cli.resolve(), args.materials / (name + "_nor_gl.png"),
                                           args.materials / (name + "_Rough.png"), "--threads", "1",
                                           "--method", *flags, "--json", "-o", target])
            target.with_suffix(".json").write_bytes(raw)
        if ktx := shutil.which("ktx"):
            subprocess.run([ktx, "validate", "--warnings-as-errors", target], check=True)
        chains.append(read(target, 1))
        if not np.array_equal(chains[0][0], chains[-1][0]):
            raise ValueError("Base changed: " + name)
    decision = json.loads((dst / "one.json").read_bytes())["assessment"]
    pick = decision["selected"]
    if decision["baseline"] != "vmf" or decision[pick]["regressions"]:
        raise ValueError("Invalid selection on " + name)
    rows = []
    for track in TRACK_NAMES:
        errors = sweep(chains) if track == "sweep" else measure(chains, TRACKS[track])
        for metric, values in zip(("highlight", "motion"), errors):
            rows.append((suite, name, track, pick, metric, *(f"{x:.9f}" for x in values)))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--cli", type=Path, help="If omitted, score previously baked files")
    parser.add_argument("--materials", type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--unseen-only", action="store_true")
    args = parser.parse_args()
    groups = ["unseen"] if args.unseen_only else [k for k, _ in SUITES] + ["unseen"]
    work = [(args, g, n) for g in groups for n in assets(args.materials, g, args.download)]
    if len(set(n for _, _, n in work)) != len(work):
        raise ValueError("Repeated material")
    args.folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool, (args.folder / "guard.csv").open(
            "w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        for rows in pool.map(evaluate, work):
            writer.writerows(rows)
            stream.flush()
            print(rows[0][1], rows[0][3], flush=True)
