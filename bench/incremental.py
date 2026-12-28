"""Stress a cold, fully reused and two-input incremental build. Needs Pillow, psutil."""

from collections import Counter
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import psutil
from PIL import Image, ImageChops

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cli", type=Path)
parser.add_argument("out", type=Path)
args = parser.parse_args()
with tempfile.TemporaryDirectory() as tmp, args.out.open("x", newline="") as stream:
    directory = Path(tmp)
    w = csv.writer(stream, lineterminator="\n")
    w.writerow(
        "build jobs unique baked previous duplicate wall_ms peak_rss_kib".split()
    )
    jobs = []
    with Image.open(root / "examples/normal.png") as normal:
        for i in range(128):
            file = directory / f"n-{i}.png"
            ImageChops.offset(normal, i, i // 4).save(file)
            jobs.append(
                dict(
                    name=f"item-{i}",
                    normal=file.name,
                    roughness=str(root / "examples/roughness.png"),
                )
            )
        jobs += [dict(j, name="alias-" + str(i)) for i, j in enumerate(jobs[:32])]
        manifest = directory / "jobs.json"
        manifest.write_text(json.dumps(dict(schema=1, jobs=jobs)))
        previous = None
        for name, baked in [("cold", 128), ("hot", 0), ("delta", 2)]:
            if name == "delta":
                for i in (45, 100):
                    ImageChops.offset(normal, i, 123).save(directory / f"n-{i}.png")
            out = directory / name
            cmd = [
                sys.executable,
                root / "tools/bglint_batch.py",
                manifest,
                "--cli",
                args.cli.resolve(),
                "--out",
                out,
                "--jobs",
                "4",
                "--threads",
                "1",
                "--memory-mib",
                "256",
            ]
            if previous:
                cmd.extend(["--previous", previous])
            with subprocess.Popen(cmd) as proc:
                peak = 0
                parent = psutil.Process(proc.pid)
                while proc.poll() is None:
                    try:
                        processes = [parent] + parent.children(recursive=True)
                        peak = max(
                            peak, sum(p.memory_info().rss for p in processes) // 1024
                        )
                    except psutil.NoSuchProcess:
                        pass
                    time.sleep(0.005)
                assert proc.returncode == 0
            data = json.loads((out / "report.json").read_text())
            counts = Counter(j["source"] for j in data["jobs"])
            assert (
                counts["bake"] == baked
                and counts["previous"] == 128 - baked
                and counts["reuse"] == 32
            )
            hashes = [j["outputs"] for j in data["jobs"]]
            if previous:
                assert [i for i in range(len(jobs)) if last[i] != hashes[i]] == (
                    [45, 100] if baked else []
                )
            last, previous = hashes, out
            w.writerow(
                [
                    name,
                    len(jobs),
                    128,
                    baked,
                    counts["previous"],
                    counts["reuse"],
                    data["wall_ms"],
                    peak,
                ]
            )
