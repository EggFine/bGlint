"""Isolated Linux cost protocol for the 2.15 study. Use a quiet machine and a fresh directory."""

import argparse
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from compatibility import payload
from sweep_bakes import inputs
from sweep_protocol import sha

PROCEDURAL = [
    "aa1641712ee8f3bf4c66b87d1171c7179b9518db4a81f904be39fe14e7315255",
    "95b0bbab44b4a42255492c4323bb650df96630221d30fbd41433db71ab36647c",
]


def timed(args):
    start = time.perf_counter()
    with subprocess.Popen(args, stdout=subprocess.DEVNULL) as p:
        _, status, stats = os.wait4(p.pid, 0)
        elapsed = time.perf_counter() - start
        p.returncode = os.waitstatus_to_exitcode(status)
        if p.returncode:
            raise subprocess.CalledProcessError(p.returncode, args)
        return elapsed, stats.ru_maxrss


def summarize(rows):
    if len(rows) != 13:
        raise ValueError("Incomplete paired measurements")
    if any(
        not math.isfinite(r["seconds"])
        or r["seconds"] <= 0
        or type(r["peak_kib"]) is not int
        or r["peak_kib"] <= 0
        or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        for r in rows
    ):
        raise ValueError("Invalid timing or missing payload hash")
    for i in range(6):
        group = rows[2 * i : 2 * i + 2]
        if [r["arm"] for r in group] != (
            ["angular", "joint"] if i % 2 else ["joint", "angular"]
        ) or any(r["pair"] != i for r in group):
            raise ValueError("Invalid alternating pair")
    if rows[-1]["arm"] != "guarded" or rows[-1]["pair"] != 6:
        raise ValueError("Missing workflow measurement")
    stats = {}
    for kind in ("joint", "angular", "guarded"):
        selected = [r for r in rows if r["arm"] == kind and r["pair"] != 0]
        if len({r["sha256"] for r in rows if r["arm"] == kind}) != 1:
            raise ValueError("Unstable payload")
        stats[kind] = {
            "median_seconds": statistics.median(r["seconds"] for r in selected),
            "peak_kib": max(r["peak_kib"] for r in selected),
            "count": len(selected),
        }
    if len({tuple(r["mip_bytes"]) for r in rows}) != 1:
        raise ValueError("Inconsistent layout")
    stats["time_ratio"] = (
        stats["angular"]["median_seconds"] / stats["joint"]["median_seconds"]
    )
    stats["memory_ratio"] = stats["angular"]["peak_kib"] / stats["joint"]["peak_kib"]
    stats["within_budget"] = stats["time_ratio"] <= 2 and stats["memory_ratio"] <= 1.5
    return stats


def run(a):
    if not sys.platform.startswith("linux"):
        raise ValueError("This CPU protocol uses Linux wait4 RSS in KiB")
    small = inputs(a.inputs, "forest_ground_05")
    large = [a.generated / ("4096-" + k + ".png") for k in ("normal", "roughness")]
    if list(map(sha, large)) != PROCEDURAL:
        raise ValueError("Unexpected generated 4K inputs")
    a.out.mkdir(parents=True)
    for size, images in [(1024, small), (4096, large)]:
        records = []
        with tempfile.TemporaryDirectory(dir=a.out) as tmp:
            folder = Path(tmp)

            def sample(arm, i, folder=folder, images=images, size=size):
                file = folder / "chain.ktx2"
                if arm == "guarded":
                    cmd = [
                        a.cli,
                        *images,
                        "--method",
                        "guarded",
                        "--threads",
                        "4",
                        "-o",
                        file,
                    ]
                else:
                    cmd = [a.tool, arm, *images, "4", file]
                elapsed, peak = timed(cmd)
                dims, _, mips = payload(file)
                if dims != (37, size, size, 0, size.bit_length()):
                    raise ValueError("Wrong format or dimensions")
                lengths = list(map(len, mips))
                checksum = sha(file)
                file.unlink()
                print(size, i, arm, round(elapsed, 3), peak, flush=True)
                return {
                    "pair": i,
                    "arm": arm,
                    "seconds": elapsed,
                    "peak_kib": peak,
                    "mip_bytes": lengths,
                    "sha256": checksum,
                }

            for i in range(6):
                for arm in ("angular", "joint") if i % 2 else ("joint", "angular"):
                    records.append(sample(arm, i))
                    (a.out / f"{size}-partial.json").write_text(json.dumps(records))
            records.append(sample("guarded", 6))
            result = {
                "size": size,
                "threads": 4,
                "inputs": list(map(sha, images)),
                "trial_sha256": sha(a.tool),
                "cli_sha256": sha(a.cli),
                "runs": records,
                "summary": summarize(records),
            }
            (a.out / f"{size}.json").write_text(
                json.dumps(result, allow_nan=False, indent=2) + "\n"
            )
            print(result["summary"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("tool", "cli", "inputs", "generated", "out"):
        p.add_argument(name, type=Path)
    run(p.parse_args())
