"""Replay both block layouts and check the post-assembly acceptance rule."""

from pathlib import Path
import argparse
import subprocess
import csv
import json
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("cli", type=Path)
p.add_argument("materials", type=Path)
p.add_argument("out", type=Path)
args = p.parse_args()
with args.out.open("x", newline="", buffering=1) as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        "material layout selected proposed applied accepted local_before local_trial before_log after_log before_motion after_motion".split()
    )
    for name in (
        "rocks_ground_01",
        "double_brick_floor",
        "stone_wall_04",
        "exterior_wall_cladding_03",
    ):
        for layout in ("bc7", "bc5-bc7"):
            with tempfile.TemporaryDirectory() as tmp:
                cmd = [
                    args.cli.resolve(),
                    args.materials / (name + "_nor_gl.png"),
                    args.materials / (name + "_Rough.png"),
                    "--format",
                    layout,
                    "--method",
                    "auto",
                    "--threads",
                    "3",
                    "--perceptual",
                    "--json",
                    "-o",
                    Path(tmp) / "0.ktx2",
                ]
                if layout != "bc7":
                    cmd += ["--roughness-output", Path(tmp) / "1.ktx2"]
                info = json.loads(subprocess.check_output(cmd))
                for file in Path(tmp).glob("*.ktx2"):
                    subprocess.run(
                        ["ktx", "validate", "--warnings-as-errors", file], check=True
                    )
                a = info["perceptual"]
                b = info["feedback"]
                score = info["assessment"][info["selected"]]
                assert a["local_proposal"] <= a["local_before"]
                assert (
                    score["highlight"] <= b["initial_highlight"]
                    and score["motion"] <= b["initial_motion"]
                )
                writer.writerow(
                    [
                        name,
                        layout,
                        info["selected"],
                        a["proposed_blocks"],
                        a["applied_blocks"],
                        int(a["accepted"]),
                        a["local_before"],
                        a["local_proposal"],
                        b["initial_highlight"],
                        score["highlight"],
                        b["initial_motion"],
                        score["motion"],
                    ]
                )
