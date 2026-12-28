"""Headless Blender round-trip of verified single, ellipse, dual and angular previews."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("work", type=Path)
p.add_argument("out", type=Path)
p.add_argument("--blender", default="blender")
args = p.parse_args()
script = Path(__file__).resolve().parents[1] / "tools/bglint_blender.py"
args.out.mkdir(parents=True)
with (args.out / "assets.csv").open("x", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow("collection name method lod sha256".split())
    for suite in ["ambient23", "polyhaven23"]:
        batch = args.work / suite / "ten" / "report.json"
        for job in json.loads(batch.read_bytes())["jobs"][-5:]:
            n = job["name"]
            dst = args.out / (n + ".blend")
            head = [
                args.blender,
                "-b",
                "--factory-startup",
                "-t",
                "2",
                "--python-exit-code",
                "1",
            ]
            subprocess.run(
                [
                    *head,
                    "-P",
                    script,
                    "--",
                    batch,
                    "--asset",
                    n,
                    "--mip",
                    "3",
                    "--peak-preview",
                    "--blend",
                    dst,
                ],
                check=True,
            )
            sha = job["outputs"][n + ".ktx2"]["sha256"]
            check = f"""import bpy
m=next(m for m in bpy.data.materials if m.asset_data and 'bGlint_mip' in m)
assert m['bGlint_sha256']=={sha!r} and m['bGlint_mip']==3
images=[node.image for node in m.node_tree.nodes if node.type=='TEX_IMAGE']
assert images and all(i.packed_file and tuple(i.size)==(128,128) and i.colorspace_settings.name=='Non-Color' for i in images)
"""
            subprocess.run([*head, dst, "--python-expr", check], check=True)
            writer.writerow([suite, n, job["options"]["method"], 3, sha])
