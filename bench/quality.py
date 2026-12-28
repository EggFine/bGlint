"""Bake, validate and measure the 0.5 candidates and selected KTX2s."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np

from motion import FRAMES, WIDTH, HEIGHT, reference, integral, metrics, trilinear
from standalone import TRACKS, assets, read, shade, measure

SUITES = (("initial", "polyhaven"), ("holdout", "holdout"), ("validation", "validation"),
          ("blind", "blind"))
DIRECT = ("fit", "refine", "joint", "dual")
METHODS = (*DIRECT, "one", "auto")
TRACK_NAMES = (*TRACKS, "sweep")
SCORE_HEADER = ("suite", "material", "track", "method", "log_rmse", "delta_log_rmse")
DECISION_HEADER = ("suite", "material", "method", "selected", "bytes", "bake_ms",
                   "probe_highlight", "probe_motion", "regressions")


def inventory():
    for suite, manifest in SUITES:
        for line in Path(__file__).with_name(manifest + ".txt").read_text().splitlines():
            filename = line.split()[0]
            if filename.endswith("_Rough.png"):
                yield suite, filename.removesuffix("_Rough.png")


def generate(folder, tool, png, download):
    for suite, _ in SUITES:
        for name in assets(png, suite, download):
            dst = folder / name
            dst.mkdir(parents=True)
            for method in METHODS:
                flags = (["--method", "auto", "--max-layers", "1"] if method == "one"
                         else ["--method", method])
                if method in ("one", "auto"):
                    flags.append("--legacy")
                target = dst / (method + ".ktx2")
                raw = subprocess.check_output([tool.resolve(), png / (name+"_nor_gl.png"),
                                               png / (name+"_Rough.png"), *flags,
                                               "--threads", "4", "--json", "-o", target])
                (dst / (method + ".json")).write_bytes(raw)
            print("Baked", name, flush=True)


def repeat_sample(chain, x, y, lod):
    # Work in a local window with one extra texel at either edge so interpolation
    # remains continuous when passing through the repeating tile boundary.
    lo = int(lod)
    origin = np.floor([x[0]/2**(lo+1)-1, y[0]/2**(lo+1)-1]).astype(int)*2**(lo+1)
    levels = [None]*lo
    for i in [lo, lo+1]:
        size = 2**i
        h, w = chain[i].shape[:2]
        ix = np.arange(origin[0]//size, int(np.ceil(x[-1]/size))+2) % w
        iy = np.arange(origin[1]//size, int(np.ceil(y[-1]/size))+2) % h
        levels.append(chain[i][np.ix_(iy, ix)])
    return trilinear(levels, x-origin[0], y-origin[1], lod)


def sweep(chains, base=None):
    # A separate test with changing light, view, LOD and a periodic seam.
    frames = np.empty((FRAMES, 1+len(chains), HEIGHT, WIDTH))
    if base is None:
        base = chains[0][0]
    h, w = base.shape[:2]
    for i in range(FRAMES):
        t = i/(FRAMES-1)
        a = np.pi*t
        lod = .35 + 3.3*np.sin(a)**2
        angles = (12+48*t, 27-91*t, 16+147*t)
        x = 45*np.cos(a) + (np.arange(WIDTH+1)-WIDTH/2)*2**lod
        y = 440+77*np.sin(2*a) + (np.arange(HEIGHT+1)-HEIGHT/2)*2**lod
        ix = np.arange(np.floor(x[0]), np.ceil(x[-1]), dtype=int)
        iy = np.arange(np.floor(y[0]), np.ceil(y[-1]), dtype=int)
        prefix = integral(shade(base[np.ix_(iy % h, ix % w)], angles))
        frames[i, 0] = reference(prefix, x-ix[0], y-iy[0])
        for j, chain in enumerate(chains, 1):
            frames[i, j] = shade(repeat_sample(chain, x, y, lod), angles)
    if not np.isfinite(frames).all():
        raise ValueError("Invalid sweep radiance")
    return metrics(frames)


def assess(folder, suite, name):
    dst = folder / name
    docs = {m: json.loads((dst/(m+".json")).read_bytes()) for m in METHODS}
    audit = docs["auto"]["assessment"]
    one = docs["one"]["assessment"]
    if one["selected"] != audit["single"] or one["selected"] == "dual":
        raise ValueError(f"Single-layer selection mismatch on {name}")
    decisions, scores = [], []
    for m in METHODS:
        actual = docs[m].get("assessment", {}).get("selected", m)
        target = dst / (m+".ktx2")
        if actual not in DIRECT or target.read_bytes() != (dst/(actual+".ktx2")).read_bytes():
            raise ValueError(f"Wrong output for {name}, {m}")
        if validator := shutil.which("ktx"):
            subprocess.run([validator, "validate", "--warnings-as-errors", target], check=True)
        if docs[m]["bytes"] != target.stat().st_size:
            raise ValueError(f"Wrong byte count on {target}")
        stats = audit[actual]
        decisions.append((suite, name, m, actual, docs[m]["bytes"], docs[m]["bake_ms"],
                          stats["highlight"], stats["motion"], stats["regressions"]))
    # Only the four unique outputs require scoring after the byte-for-byte check.
    chains = [read(dst/(m+".ktx2"), 2 if m == "dual" else 1) for m in DIRECT]
    if (not all(np.array_equal(chains[0][0], c[0]) for c in chains[1:3]) or
            not np.array_equal(chains[0][0][:, :, [0, 1, 3]], chains[3][0][:, :, :3])):
        raise ValueError("Mismatched level zero")
    for tag in TRACK_NAMES:
        a, b = sweep(chains) if tag == "sweep" else measure(chains, TRACKS[tag])
        for m, x, y in zip(DIRECT, a, b):
            scores.append((suite, name, tag, m, f"{x:.9f}", f"{y:.9f}"))
    return decisions, scores


def evaluate(folder):
    with (folder / "choices.csv").open("w", newline="") as d, \
            (folder / "cameras.csv").open("w", newline="") as s:
        decisions, scores = [csv.writer(f, lineterminator="\n") for f in (d, s)]
        decisions.writerow(DECISION_HEADER)
        scores.writerow(SCORE_HEADER)
        for suite, name in inventory():
            ds, ss = assess(folder, suite, name)
            decisions.writerows(ds)
            scores.writerows(ss)
            d.flush()
            s.flush()
            print("Scored", name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bake", type=Path, help="bGlint CLI, omit to rescore an existing run")
    parser.add_argument("--materials", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if bool(args.bake) != bool(args.materials) or (args.download and not args.bake):
        parser.error("Pass --bake and --materials together when downloading or baking")
    if args.bake:
        generate(args.output, args.bake, args.materials, args.download)
    evaluate(args.output)
