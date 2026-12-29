"""Verify paired batches from production.py, including a change confined to camera motion."""

import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(a):
    base = json.loads((ROOT / "examples/motion.json").read_bytes())
    base["tracks"] = base["tracks"][:1]
    first = a.work / "camera.json"
    first.write_text(json.dumps(base))
    for f in base["tracks"][0]["frames"]:
        f[0] += 0.09
    second = a.work / "pan.json"
    second.write_text(json.dumps(base))
    with (a.work / "motion.csv").open("x", newline="", buffering=1) as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["suite", "phase", "seconds", "rebaked", "measured", "reused", "wrong", "pass", "exceeded", "inconclusive"]
        )
        for suite in ["ambient23", "polyhaven23"]:
            root = a.work / suite
            previous = None
            prior = {}
            for phase, expected in [
                ("cold", 50),
                ("one", 1),
                ("ten", 10),
                ("path", 50),
                ("warm", 0),
            ]:
                batch = root / (phase if phase in ("cold", "one", "ten") else "ten")
                if a.wait:
                    deadline = time.monotonic() + 1800
                    while (
                        not (batch / "report.json").exists()
                        and time.monotonic() < deadline
                    ):
                        time.sleep(4)
                manifest = json.loads((batch / "report.json").read_bytes())
                target = root / ("verify-" + phase)
                paths = first if phase in ("cold", "one", "ten") else second
                cmd = [
                    sys.executable,
                    ROOT / "tools/bglint_verify.py",
                    batch,
                    "--html",
                    a.html,
                    "--paths",
                    paths,
                    "--out",
                    target,
                    "--software",
                ]
                if a.checkpoint:
                    cmd.extend(["--resume", root / "checkpoints"])
                if a.chromium:
                    cmd += ["--chromium", a.chromium]
                if previous:
                    cmd += ["--previous", previous]
                log = root / (phase + ".log")
                start = time.monotonic()
                if target.exists():
                    raise ValueError(
                        "Use a fresh workload directory. Existing results: "
                        + str(target)
                    )
                with log.open("w") as f:
                    subprocess.run(cmd, stdout=f, check=True)
                elapsed = round(time.monotonic() - start, 3)
                report = json.loads((target / "report.json").read_bytes())
                checks = {j["name"]: j["checks"][0] for j in report["jobs"]}
                assert (
                    len(checks) == 50
                    and report["tracks"] == json.loads(paths.read_bytes())["tracks"]
                )
                new = {name for name, c in checks.items() if not c["reused"]}
                baked = (
                    {j["name"] for j in manifest["jobs"] if j["source"] == "bake"}
                    if phase not in ("path", "warm")
                    else set()
                )
                wanted = set(checks) if phase == "path" else baked
                wrong = len(new.symmetric_difference(wanted))
                counts = [
                    sum(c["status"] == k for c in checks.values())
                    for k in ("pass", "exceeded", "inconclusive")
                ]
                w.writerow(
                    [
                        suite,
                        phase,
                        elapsed,
                        len(baked),
                        len(new),
                        50 - len(new),
                        wrong,
                        *counts,
                    ]
                )
                assert wrong == counts[2] == 0 and len(new) == expected
                if previous:
                    for n, c in checks.items():
                        if c["reused"]:
                            assert (prior[n]["key"], prior[n]["sha256"]) == (
                                c["key"],
                                c["sha256"],
                            )
                prior = checks
                previous = target
                print(suite, phase, elapsed, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("html", type=Path)
    p.add_argument("--chromium")
    p.add_argument(
        "--checkpoint",
        action="store_true",
        help="Exercise per-trajectory checkpoints alongside previous reports",
    )
    p.add_argument("--wait", action="store_true")
    run(p.parse_args())
