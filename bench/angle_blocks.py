"""Compare decoded block objective before/after local re-encoding, independently of screen error."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from directional import manifest

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cli", type=Path)
parser.add_argument("materials", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
args.output.mkdir(parents=True)
with (args.output / "blocks.csv").open("x", newline="", buffering=1) as out:
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow("material method layout bytes blocks improved loss_before loss_after".split())
    for name in ("rocks_ground_01", "stacked_stone_wall", "synthetic_wood"):
        paths = [args.materials/(name+s) for s in ("_nor_gl.png", "_Rough.png")]
        inputs = {**manifest("unseen.txt"), **manifest("angles.txt")}
        for path in paths:
            if sha256(path.read_bytes()).hexdigest() != inputs[path.name][0]:
                raise ValueError(f"Wrong input: {path}")
        for method in ("directional", "radial"):
            for layout in ("bc7", "bc5-bc7"):
                stem = name + "-" + method + "-" + layout
                files = [args.output / (stem+".ktx2")]
                cmd = [args.cli.resolve(), *paths, "--method", method, "--format", layout, "--json",
                       "--threads", "3", "-o", files[0]]
                if layout == "bc5-bc7":
                    files.append(args.output/(stem+"-zw.ktx2"))
                    cmd += ["--roughness-output", files[1]]
                r = json.loads(subprocess.check_output(cmd))
                for f in files:
                    if exe := shutil.which("ktx"):
                        subprocess.run([exe, "validate", "--warnings-as-errors", f], check=True)
                assert r["final_loss"] <= r["initial_loss"]
                writer.writerow([name, method, layout, r["bytes"], sum(max(1,256 >> i)**2 for i in range(11)),
                                 r["optimized_blocks"], r["initial_loss"], r["final_loss"]])
                print(stem, "validated", flush=True)
