"""Score KTX2s after independent Pillow decoding, against an uncompressed reference."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
import shutil
import struct
import subprocess

import numpy as np
from PIL import Image

from quality import assets, measure, read, sweep, TRACK_NAMES, TRACKS

STRESS = {"blue_metal_plate", "wood_table_001", "brown_leather", "metal_plate_02"}
HEADER = ("suite", "material", "format", "track", "metric", "before", "selected",
          "feedback", "bytes", "vmf", "preselect", "auto")


def blocks(path, codec):
    if ktx := shutil.which("ktx"):
        subprocess.run([ktx, "validate", "--warnings-as-errors", path], check=True)
    raw = path.read_bytes()
    fmt, size, w, h, d, layers, faces, n, scheme = struct.unpack_from("<9I", raw, 12)
    expected = 141 if codec == 5 else 145
    if (fmt, size, d, layers, faces, scheme) != (expected, 1, 0, 0, 1, 0) or n != max(w, h).bit_length():
        raise ValueError("Unexpected KTX2 format")
    levels = []
    end = len(raw)
    for i in range(n):
        p, count, length = struct.unpack_from("<QQQ", raw, 80 + 24*i)
        if (count != length or p % 16 or p+count != end or
                count != ((w+3)//4)*((h+3)//4)*16):
            raise ValueError("Invalid BC level span")
        mode = "RGB" if codec == 5 else "RGBA"
        im = Image.frombytes(mode, (w, h), raw[p:end], "bcn", (codec, "BC"+str(codec)))
        levels.append(np.array(im))
        w, h, end = max(1, w//2), max(1, h//2), p
    return levels


def material(task):
    args, name, fmt = task
    suite = "stress" if name in STRESS else "unseen"
    folder = args.folder / fmt / name
    folder.mkdir(parents=True, exist_ok=True)

    def bake(key, method, layout):
        out = folder / (key + ".ktx2")
        other = folder / (key + "-r.ktx2")
        if args.cli:
            cmd = [args.cli.resolve(), args.materials / (name+"_nor_gl.png"),
                   args.materials / (name+"_Rough.png"), "--threads", "1", "--method",
                   method, "--format", layout, "-o", out, "--json"]
            if args.feedback and method == "auto":
                cmd.append("--feedback")
            if layout == "bc5-bc7":
                cmd.extend(["--roughness-output", other])
            out.with_suffix(".json").write_bytes(subprocess.check_output(cmd))
        doc = json.loads(out.with_suffix(".json").read_bytes())
        if layout == "rgba8":
            return read(out, 1)[0]
        if layout == "bc7":
            levels = blocks(out, 7)
        else:
            levels = blocks(out, 5)
            for a, b in zip(levels, blocks(other, 7), strict=True):
                a[:, :, 2] = b[:, :, 1]
        return doc, [a.astype("f8")/255 for a in levels]

    base = bake("reference", "vmf", "rgba8")
    info, auto = bake("auto", "auto", fmt)
    before = info["before_compression"]
    _, vmf = bake("vmf", "vmf", fmt)
    prior = vmf if before == "vmf" else bake("preselect", before, fmt)[1]
    picked = info["selected"]
    feedback = info["feedback"]["accepted"]
    if not all(np.array_equal(c[0], auto[0]) for c in (prior, vmf)):
        raise ValueError("Compressed base differs across methods")
    if not feedback and picked in ("vmf", before):
        check = vmf if picked == "vmf" else prior
        if not all(np.array_equal(a, b) for a, b in zip(auto, check, strict=True)):
            raise ValueError("Compressed selection mismatch")
    chains = [vmf, prior, auto]
    rows = []
    for track in TRACK_NAMES:
        score = sweep(chains, base) if track == "sweep" else measure(chains, TRACKS[track], base)
        for label, scores in zip(("highlight", "motion"), score):
            rows.append((suite, name, fmt, track, label, before, picked, int(feedback),
                         info["bytes"], *(f"{x:.9f}" for x in scores)))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--materials", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--feedback", action="store_true")
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    names = assets(args.materials, "unseen", args.download)
    for group in ("initial", "holdout"):
        names.extend(n for n in assets(args.materials, group, args.download) if n in STRESS)
    assert len(set(names)) == len(names) == 16
    tasks = [(args, n, f) for n in names for f in ("bc5-bc7", "bc7")]
    args.folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool, (args.folder / "blocks.csv").open(
            "w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(HEADER)
        for group in pool.map(material, tasks):
            writer.writerows(group)
            print(*group[0][1:3], *group[0][5:8], flush=True)
            out.flush()
