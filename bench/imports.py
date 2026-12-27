"""Prepare glTF data and benchmark cold/warm bEngine CPU imports."""
import argparse
import csv
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

from scene import fixture, write


def assets(root, download):
    manifest = Path(__file__).with_name("polyhaven.txt")
    names = []
    root.mkdir(parents=True, exist_ok=True)
    for row in manifest.read_text().splitlines():
        filename, sha, url = row.split()
        path = root / filename
        if download and not path.exists():
            with urllib.request.urlopen(url, timeout=60) as request:
                data = request.read()
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError(f"Unexpected download for {filename}")
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError(f"Checksum mismatch for {path}")
        if filename.endswith("_Rough.png"):
            names.append(filename.removesuffix("_Rough.png"))
    return names


def prepare(src, folder, name):
    # bEngine decodes PNGs to RGBA8 with stb. Simulate glTF ORM packing with
    # fixed occlusion and metallic, retaining the high 8 roughness bits.
    import numpy as np
    from PIL import Image
    shutil.copyfile(src / (name + "_nor_gl.png"), folder / "normal.png")
    with Image.open(src / (name + "_Rough.png")) as img:
        roughness = np.array(img)
    if roughness.ndim == 3:
        roughness = roughness[:, :, 0]
    if roughness.dtype == np.uint16:
        roughness = roughness >> 8
    if roughness.shape != (1024, 1024):
        raise ValueError(f"Unexpected roughness data for {name}")
    packed = np.full((1024, 1024, 3), 255, dtype=np.uint8)
    packed[:, :, 1] = roughness
    Image.fromarray(packed).save(folder / "mr.png")
    return write(folder, fixture())


def measure(tool, scene, mode, folder):
    dest = folder / (mode + ".ktx2")
    with tempfile.TemporaryDirectory(dir=folder) as cache:
        args = [tool, scene, cache, mode]
        cold = subprocess.check_output(args + [dest], text=True).split()
        warm = subprocess.check_output(args, text=True).split()
    if cold[:2] != ["2", "0"] or warm[:2] != ["0", "2"] or cold[2:5] != warm[2:5]:
        raise RuntimeError(f"Unexpected cache behavior for {scene} {mode}")
    selected = mode
    if mode == "auto":
        data = dest.read_bytes()
        selected = next((m for m in ("stock", "vmf", "fit")
                         if data == (folder / (m + ".ktx2")).read_bytes()), None)
        if selected is None:
            raise ValueError("Auto output differs from all three candidates")
    return int(cold[4]), cold[5], warm[5], cold[6], int(warm[1]), selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--download", action="store_true",
                        help="Download missing CC0 PNG files from Poly Haven")
    args = parser.parse_args()
    names = assets(args.sources, args.download)
    args.out.mkdir(parents=True)
    with (args.out / "imports.csv").open("x", newline="") as stream:
        csvout = csv.writer(stream, lineterminator="\n")
        csvout.writerow(("material", "method", "bc_bytes", "cold_ms", "warm_ms",
                         "cold_peak_kib_linux", "warm_texture_hits", "selected"))
        for name in names:
            folder = args.out / name
            folder.mkdir()
            scene = prepare(args.sources, folder, name)
            size = None
            for mode in ("stock", "vmf", "fit", "auto"):
                result = measure(args.tool.resolve(), scene, mode, folder)
                if size is not None and result[0] != size:
                    raise ValueError(f"Storage mismatch for {name}")
                size = result[0]
                csvout.writerow((name, mode, *result))
                stream.flush()
                print(name, mode, result, flush=True)


if __name__ == "__main__":
    main()
