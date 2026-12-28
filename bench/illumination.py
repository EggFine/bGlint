"""Replay paired HDR environment checks at two integration budgets."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.request import urlopen

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("tool", type=Path)
parser.add_argument("panoramas", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument("--download", action="store_true")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1] / "examples"
inputs = [("waves", root/"normal.png", root/"roughness.png"),
          ("rocks", root/"rocks_ground_01_nor_gl.png", root/"rocks_ground_01_Rough.png")]
sources = {"studio_small_08": "f6a989f89432eb4eee3191364a9c1ceed195c4ec3544173a3c04fd96cb91d0ba",
           "venice_sunset": "92fe2b29b1957828fb8925a57633540bbba5bf380d9285ed553443e834249352"}
with args.out.open("x", newline="", buffering=1) as out:
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow("environment material samples lod footprints views f0 auto_log_rgb radial_log_rgb".split())
    for name, digest in sources.items():
        path = args.panoramas / (name + ".hdr")
        if not path.exists() and args.download:
            url = f"https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/1k/{name}_1k.hdr"
            with urlopen(url, timeout=60) as resp:
                data = resp.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Wrong download {name}")
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Wrong input {name}")
        for material, normal, rough in inputs:
            for samples in (1024, 8192):
                data = json.loads(subprocess.check_output([args.tool.resolve(), normal, rough, path, str(samples)]))
                assert data["samples"] == samples and data["lod"] == 2
                writer.writerow([name, material, samples, data["lod"], data["footprints"], data["views"],
                                 data["f0"], data["auto_log_rgb"], data["radial_log_rgb"]])
