"""Collect a local device worksheet with both actual routing branches. No network or uploads."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from timing_report import merge

ROOT = Path(__file__).resolve().parent
MATERIALS = [
    ("rocks_ground_01", "unseen.txt", False),
    ("stacked_stone_wall", "angles.txt", True),
]
MESHES = ["plane", "ring", "bottle", "sphere"]


def control(folder, name, source):
    files = {
        r[0]: r[1]
        for r in (s.split() for s in (ROOT / source).read_text().splitlines())
    }
    paths = [folder / (name + s) for s in ("_nor_gl.png", "_Rough.png")]
    for path in paths:
        if sha256(path.read_bytes()).hexdigest() != files[path.name]:
            raise ValueError("Invalid control " + str(path))
    return paths


def run(args):
    configs = [
        (name, control(args.inputs, name, manifest), radial)
        for name, manifest, radial in MATERIALS
    ]
    args.out.mkdir(parents=True)
    reports = []
    rejected = []
    for mesh in args.mesh or MESHES:
        for name, paths, expected in configs:
            for role in ("single", "radial", "guarded"):
                stem = f"{name}-{mesh}-{role}"
                destination = args.out / (stem + ".json")
                cmd = [
                    sys.executable,
                    ROOT / "measure_timing.py",
                    args.html,
                    destination,
                    "--runs",
                    str(args.runs),
                    "--mesh",
                    mesh,
                    "--method",
                    role,
                    "--material",
                    *paths,
                    "--driver",
                    args.driver,
                    "--power",
                    args.power,
                    "--device-class",
                    args.device_class,
                ]
                if args.chromium:
                    cmd += ["--chromium", args.chromium]
                if args.check_only:
                    continue
                result = subprocess.run(cmd, capture_output=True, text=True)
                if result.returncode:
                    rejected.append(dict(case=stem, error=result.stderr.strip()[-500:]))
                    continue
                for i in range(1, args.runs + 1):
                    path = args.out / f"{stem}-{i}.json"
                    if json.loads(path.read_bytes())["guard_radial"] is not expected:
                        rejected.append(
                            dict(case=path.name, error="Unexpected guarded decision")
                        )
                    else:
                        reports.append(path)
                print(stem, "complete", flush=True)
    data = merge(reports)
    data["rejected"] += rejected
    (args.out / "summary.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    if args.check_only:
        print("Checked control hashes only. No device result.")
    elif (
        data["rejected"]
        or len(data["groups"]) != 2 * len(args.mesh or MESHES)
        or any(g["status"] == "missing runs" for g in data["groups"])
    ):
        raise SystemExit("Incomplete device matrix. Review summary.json")
    else:
        print("Results written locally. Inspect noise and budgets in summary.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("html", type=Path)
    p.add_argument("inputs", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--device-class", choices=("integrated", "discrete"), required=True)
    p.add_argument("--power", required=True)
    p.add_argument("--driver", required=True)
    p.add_argument("--runs", type=int, choices=range(3, 11), default=3)
    p.add_argument("--mesh", choices=MESHES, nargs="+")
    p.add_argument("--chromium", type=Path)
    p.add_argument("--check-only", action="store_true")
    args = p.parse_args()
    run(args)
