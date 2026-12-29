"""Check disabled-weight equivalence, scheduling and standard output stability."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from compatibility import payload
from sweep_bakes import inputs
from sweep_protocol import DOCS, sha


def run(args):
    examples = DOCS.parent / "examples"
    results = {}
    for name, images in (
        ("tiny", [examples / "normal.png", examples / "roughness.png"]),
        ("forest_ground_05", inputs(args.inputs, "forest_ground_05")),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for arm, threads in (
                ("joint", 1),
                ("zero", 4),
                ("angular", 4),
                ("angular", 1),
            ):
                dest = folder / (arm + str(threads) + ".ktx2")
                subprocess.run(
                    [args.trial, arm, *images, str(threads), dest], check=True
                )
            joint = folder / "joint1.ktx2"
            angular = folder / "angular4.ktx2"
            if sha(joint) != sha(folder / "zero4.ktx2") or sha(angular) != sha(
                folder / "angular1.ktx2"
            ):
                raise ValueError("Disabled-weight or scheduler drift")
            digests = {}
            for mode in ("auto", "fit", "guarded", "joint"):
                chains = []
                for cli in (args.old, args.cli):
                    dest = folder / ("cli-" + mode + str(len(chains)) + ".ktx2")
                    subprocess.run(
                        [cli, *images, "--method", mode, "--threads", "2", "-o", dest],
                        stdout=subprocess.DEVNULL,
                        check=True,
                    )
                    chains.append(payload(dest))
                if chains[0] != chains[1] or (
                    mode == "joint" and payload(joint) != chains[1]
                ):
                    raise ValueError(name + " " + mode)
                digests[mode] = hashlib.sha256(b"".join(chains[0][2])).hexdigest()
            results[name] = {
                "joint_and_zero": sha(joint),
                "angular": sha(angular),
                "unchanged_payloads": digests,
            }
    with args.out.open("x") as f:
        f.write(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("trial", "cli", "old", "inputs", "out"):
        parser.add_argument(k, type=Path)
    run(parser.parse_args())
