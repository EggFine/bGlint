"""Compare actual standalone KTX2 files at fractional LOD. No renderer required."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import urllib.request

import numpy as np

from motion import FRAMES, HEIGHT, WIDTH, camera, integral, metrics, reference, trilinear

TRACKS = {"near": (0, 7, 0), "off": (0, 26, 37), "oblique": (55, -36, 123)}
METHODS = ("box", "fit", "dual")


def assets(path, suite, download):
    names = []
    manifest = Path(__file__).with_name("polyhaven.txt" if suite == "initial" else suite + ".txt")
    for line in manifest.read_text().splitlines():
        filename, digest, url = line.split()
        if download and not (path / filename).exists():
            path.mkdir(exist_ok=True, parents=True)
            with urllib.request.urlopen(url, timeout=60) as response:
                raw = response.read()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"Unexpected download {filename}")
            (path / filename).write_bytes(raw)
        if hashlib.sha256((path / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Wrong input {filename}")
        if filename.endswith("_nor_gl.png"):
            names.append(filename.removesuffix("_nor_gl.png"))
    return names


def generate(tool, root, output, suite, download):
    names = assets(root, suite, download)
    for name in names:
        dst = output / name
        dst.mkdir(parents=True)
        for method in METHODS:
            target = dst / (method + ".ktx2")
            result = subprocess.check_output([tool.resolve(), root / (name+"_nor_gl.png"),
                                              root / (name+"_Rough.png"), "--threads", "4",
                                              "--method", method, "-o", target, "--json"])
            (dst / (method + ".json")).write_bytes(result)
            if validator := shutil.which("ktx"):
                subprocess.run([validator, "validate", "--warnings-as-errors", target], check=True)


def read(path, layers):
    data = path.read_bytes()
    fmt = struct.unpack_from("<9I", data, 12)
    if data[:12] != b"\xabKTX 20\xbb\r\n\x1a\n" or \
            fmt != (37, 1, 1024, 1024, 0, layers if layers > 1 else 0, 1, 11, 0):
        raise ValueError(f"Unexpected 1K texture format in {path}")
    result = []
    for i in range(11):
        size = 1024 >> i
        pos, length, raw = struct.unpack_from("<3Q", data, 80 + i*24)
        if length != layers*4*size*size or length != raw:
            raise ValueError(f"Invalid level in {path}")
        codes = np.frombuffer(data, dtype=np.uint8, count=length, offset=pos)
        pixels = codes.reshape(layers, size, size, 4)
        if layers == 2 and not np.array_equal(pixels[0, :, :, 3], 255-pixels[1, :, :, 3]):
            raise ValueError("Weights are not complementary")
        result.append(pixels.transpose(1, 2, 0, 3).reshape(size, size, 4*layers).astype("f8")/255)
    return result


def ggx(x, y, z, r, angles):
    # Alternate Smith G2 form from the analytical benchmark.
    v, light, azimuth = np.deg2rad(angles)
    inv = 1/np.sqrt(np.maximum(1e-20, x*x+y*y+z*z))
    lateral = x*np.cos(azimuth)+y*np.sin(azimuth)

    def cosine(angle):
        return np.clip((lateral*np.sin(angle)+z*np.cos(angle))*inv, 0, 1)

    nv, nl, nh = cosine(v), cosine(light), cosine((v+light)*.5)
    a2 = np.maximum(.075, r)**4
    ndf = a2 / (np.pi*(1+(a2-1)*nh**2)**2)

    def mask(c):
        return np.sqrt(1+a2*(1/np.maximum(c*c, 1e-20)-1))

    spec = ndf/(2*np.maximum(1e-10, nv)*(mask(nv)+mask(nl)))
    return np.where((nv > 0) & (nl > 0) & (nh > 0), spec, 0.)


def shade(data, angles):
    if data.shape[-1] == 3:  # Filter compressed XY *before* reconstructing Z.
        x, y, r = data.transpose(2, 0, 1)
        x, y = 2*x-1, 2*y-1
        return ggx(x, y, np.sqrt(np.maximum(0., 1-x*x-y*y)), r, angles)
    if data.shape[-1] == 4:
        x, y, z, r = data.transpose(2, 0, 1)
        return ggx(2*x-1, 2*y-1, 2*z-1, r, angles)

    def lobe(samples):
        x, y, r, a = samples.transpose(2, 0, 1)
        x, y = 2*x-1, 2*y-1
        z = np.sqrt(np.maximum(0., 1-x*x-y*y))
        return a*ggx(x, y, z, r, angles)

    return lobe(data[:, :, :4]) + lobe(data[:, :, 4:])


def measure(chains, angles, base=None):
    # All methods use the same RGB reference, including the two-layer variant.
    prefix = integral(shade(chains[0][0] if base is None else base, angles))
    frames = np.empty((FRAMES, 1+len(chains), HEIGHT, WIDTH))
    for i in range(FRAMES):
        x, y, lod = camera(i)
        frames[i, 0] = reference(prefix, x, y)
        for j, chain in enumerate(chains, 1):
            frames[i, j] = shade(trilinear(chain, x, y, lod), angles)
    if not np.isfinite(frames).all():
        raise ValueError("Invalid radiance")
    return metrics(frames)


def evaluate(folder):
    names = sorted(p.parent.name for p in folder.glob("*/dual.ktx2"))
    if not names:
        raise ValueError("Missing standalone results")
    scores = []
    with (folder / "standalone.csv").open("w", newline="") as f, \
            (folder / "bakes.csv").open("w", newline="") as g:
        rows = csv.writer(f, lineterminator="\n")
        bakes = csv.writer(g, lineterminator="\n")
        rows.writerow(("material", "track", "method", "log_rmse", "delta_log_rmse"))
        bakes.writerow(("material", "method", "bake_ms", "bytes", "split_texels", "filtered_texels"))
        for name in names:
            chains = []
            for method in METHODS:
                doc = json.loads((folder / name / (method+".json")).read_text())
                chain = read(folder / name / (method+".ktx2"), 2 if method == "dual" else 1)
                count = sum(i["split"] for i in doc.get("mips", ()))
                bakes.writerow((name, method, doc["bake_ms"], doc["bytes"], count, 349525))
                chains.append(chain)
            if not np.array_equal(chains[0][0], chains[1][0]):
                raise ValueError("Single-layer bases differ")
            if not np.array_equal(chains[0][0][:, :, [0, 1, 3]], chains[2][0][:, :, :3]):
                raise ValueError("Base XY or roughness differs")
            for tag, angles in TRACKS.items():
                a, b = measure(chains, angles)
                for method, x, y in zip(METHODS, a, b):
                    rows.writerow((name, tag, method, f"{x:.9f}", f"{y:.9f}"))
                scores.append([a, b])
                print(name, tag, a.round(5), b.round(5), flush=True)
            f.flush()
    results = np.array(scores)
    print(METHODS, "Mean of track errors", results.mean(axis=0))
    print("Better than fit", (results < results[:, :, 1:2]).sum(axis=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bake", type=Path, help="Path to bGlint executable")
    parser.add_argument("--materials", type=Path, help="Verified PNGs listed in polyhaven.txt")
    parser.add_argument("--suite", choices=("initial", "holdout"), default="initial")
    parser.add_argument("--download", action="store_true", help="Download missing CC0 input files")
    args = parser.parse_args()
    if bool(args.bake) != bool(args.materials):
        parser.error("Use --bake and --materials together")
    if args.bake:
        generate(args.bake, args.materials, args.output, args.suite, args.download)
    evaluate(args.output)
