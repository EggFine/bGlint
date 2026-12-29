"""Separate length signals under explicit trilinear weights, without approximating native AF."""

import argparse
import csv
from itertools import product
import json
from math import floor, fsum, isclose, sqrt
from pathlib import Path
import struct
import subprocess

MATERIALS = ("forest_ground_05", "mixed_brick_wall", "coral_ground_02")
COLUMNS = "material sample u v lod taps encoding quantization cancellation total aligned equal_lengths".split()


class Texture:
    def __init__(self, path):
        self.data = path.read_bytes()
        fmt, _, self.w, self.h, depth, layers, faces, n, compression = (
            struct.unpack_from("<9I", self.data, 12)
        )
        assert (fmt, depth, layers, faces, compression) == (
            37,
            0,
            0,
            1,
            0,
        ) and n == max(self.w, self.h).bit_length()
        self.offsets = [
            struct.unpack_from("<Q", self.data, 80 + 24 * i)[0] for i in range(n)
        ]

    def read(self, level, x, y):
        width, height = max(1, self.w >> level), max(1, self.h >> level)
        offset = self.offsets[level] + 4 * ((y % height) * width + (x % width))
        return tuple(self.data[offset : offset + 4])


def split(x):
    a = floor(x)
    return ((a, 1 - (x - a)), (a + 1, x - a))


def norm(x):
    return sqrt(fsum(c * c for c in x))


def terms(base, radial, tail, u, v, lod):
    """Compute 1-|sum w_i v_i| before the shader's saturation."""
    taps = []
    for level, w in split(lod):
        if not w:
            continue
        for (x, a), (y, b) in product(
            split(u * max(1, base.w >> level) - 0.5),
            split(v * max(1, base.h >> level) - 0.5),
        ):
            if not w * a * b:
                continue
            src = base.read(level, x, y)
            dst = radial.read(level, x, y)
            peak = tail.read(level, x, y)
            drop = min(102, max(0, src[3] - peak[2])) if level else 0
            assert src[3] == dst[3] == peak[3]
            assert (
                tuple((2 * c * (255 - drop) + 255 * drop + 255) // 510 for c in src[:3])
                == dst[:3]
            )
            vec = tuple(2 * c / 255 - 1 for c in dst[:3])
            taps.append((a * b * w, drop / 255, vec, norm(vec)))
    assert isclose(fsum(t[0] for t in taps), 1)
    encoded = fsum(w * d for w, d, _, _ in taps)
    quantized = fsum(w * (1 - d - r) for w, d, _, r in taps)
    length = norm([fsum(w * vec[i] for w, _, vec, _ in taps) for i in range(3)])
    aligned = 1 - fsum(w * r for w, _, _, r in taps)
    cancellation = 1 - aligned - length
    equal = 1 - norm([fsum(w * vec[i] / r for w, _, vec, r in taps) for i in range(3)])
    assert (
        cancellation >= -1e-14
        and equal >= -1e-14
        and abs(encoded + quantized - aligned) < 1e-13
    )
    assert abs(encoded + quantized + cancellation - (1 - length)) < 1e-13
    return len(taps), encoded, quantized, cancellation, 1 - length, aligned, equal


def run(a):
    if a.cli:
        a.tails.mkdir(parents=True, exist_ok=True)
        for n in MATERIALS:
            subprocess.run(
                [
                    a.cli.resolve(),
                    a.inputs / (n + "_nor_gl.png"),
                    a.inputs / (n + "_Rough.png"),
                    "--method",
                    "directional",
                    "-o",
                    a.tails / (n + ".ktx2"),
                ],
                check=True,
            )
    with a.out.open("x", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        for n in MATERIALS:
            folder = a.bakes / n
            base, radial, tail = map(
                Texture,
                [folder / "auto.ktx2", folder / "radial.ktx2", a.tails / (n + ".ktx2")],
            )
            # Deterministic explicit footprints, including wrapping and endpoint LODs.
            rows = [(i / 37, ((19 * i) % 37) / 37, (i % 21) * 0.5) for i in range(128)]
            raw = json.loads((a.captures / (n + "--light-flat.json")).read_bytes())
            rows.extend(
                (*p["uv"], p["isotropic_lod_estimate"])
                for p in raw["diagnosis"]["footprints"]
            )
            for i, (u, v, lod) in enumerate(rows):
                w.writerow([n, i, u, v, lod, *terms(base, radial, tail, u, v, lod)])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("bakes", "captures", "tails", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--inputs", type=Path)
    ap.add_argument("--cli", type=Path)
    args = ap.parse_args()
    if bool(args.cli) != bool(args.inputs):
        ap.error("Specify both --inputs and --cli to generate directional maps")
    run(args)
