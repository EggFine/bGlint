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
    ("rocks_ground_01", "unseen.txt", False, "camera"),
    ("stacked_stone_wall", "angles.txt", True, "camera"),
    ("concrete_block_wall_02", "validation21.txt", True, "light"),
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
        (name, control(args.inputs, name, source), radial, motion)
        for name, source, radial, motion in MATERIALS
    ]
    meshes = args.mesh or MESHES
    if len(set(meshes)) != len(meshes):
        raise ValueError("Duplicate mesh")
    args.out.mkdir(parents=True)
    if args.check_only:
        print("Checked three control pairs. No device result.")
        return
    if not args.software_test and not (
        args.driver and args.power and args.device_class
    ):
        raise ValueError("Device class, power state and driver are required")
    reports = []
    rejected = []

    def collect(mesh, config, rounds, suffix):
        name, paths, expected, motion = config
        local = []
        for role in ("single", "radial", "guarded"):
            stem = f"{name}-{mesh}-{role}{suffix}"
            destination = args.out / (stem + ".json")
            cmd = [
                sys.executable,
                ROOT / "measure_timing.py",
                args.html,
                destination,
                "--runs",
                str(rounds),
                "--mesh",
                mesh,
                "--method",
                role,
                "--motion",
                motion,
                "--material",
                *paths,
            ]
            if args.software_test:
                cmd += ["--software-test"]
            else:
                cmd += [
                    "--driver",
                    args.driver,
                    "--power",
                    args.power,
                    "--device-class",
                    args.device_class,
                ]
            if args.pairs:
                cmd += ["--pairs", args.pairs]
            if args.chromium:
                cmd += ["--chromium", args.chromium]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode:
                rejected.append(dict(case=stem, error=result.stderr.strip()[-500:]))
                continue
            for i in range(1, rounds + 1):
                path = args.out / f"{stem}-{i}.json"
                r = json.loads(path.read_bytes())
                if r["guard_radial"] is not expected or r["motion_path"] != motion:
                    rejected.append(
                        dict(case=path.name, error="Unexpected decision or path")
                    )
                else:
                    local.append(path)
            print(stem, "complete", flush=True)
        return local

    for mesh in meshes:
        for config in configs:
            current = collect(mesh, config, args.runs, "")
            reports.extend(current)
            if args.software_test or not args.extra_runs:
                continue
            if any(g["status"] == "inconclusive" for g in merge(current)["groups"]):
                reports.extend(collect(mesh, config, args.extra_runs, "-extra"))
    data = merge(reports)
    if args.software_test:
        if data["groups"] or len(data["rejected"]) != len(reports):
            raise ValueError("Unexpected device acceptance")
        data = {
            "software_only": True,
            "groups": [],
            "rejected": [],
            "software_reports": [p.name for p in reports],
        }
    data["rejected"] += rejected
    (args.out / "summary.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    if (
        data["rejected"]
        or (
            not args.software_test and len(data["groups"]) != len(configs) * len(meshes)
        )
        or len(reports) < 3 * args.runs * len(configs) * len(meshes)
        or any(g["status"] == "missing runs" for g in data["groups"])
    ):
        raise SystemExit("Incomplete device matrix. Review summary.json")
    print(
        "Software only, excluded from device budgets."
        if args.software_test
        else "Review noise and budgets in summary.json. Over-budget and uncertain cases stay manual."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("html", type=Path)
    p.add_argument("inputs", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--device-class", choices=("integrated", "discrete"))
    p.add_argument("--power")
    p.add_argument("--driver")
    p.add_argument("--runs", type=int, choices=range(3, 11), default=3)
    p.add_argument("--mesh", choices=MESHES, nargs="+")
    p.add_argument("--chromium", type=Path)
    p.add_argument("--pairs", type=Path)
    p.add_argument(
        "--extra-runs",
        type=int,
        choices=(0, 3, 4, 5),
        default=3,
        help="Additional launches per noisy comparison",
    )
    p.add_argument(
        "--software-test", action="store_true", help="Separate software-only control"
    )
    p.add_argument("--check-only", action="store_true")
    args = p.parse_args()
    run(args)
