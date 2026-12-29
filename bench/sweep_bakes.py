"""Generate one angular trial arm on the historical development panel."""

import argparse
import csv
import json
import subprocess
import tempfile
from pathlib import Path

from compatibility import payload
from sweep_protocol import DOCS, sha


def materials():
    with (DOCS / "v26/measures.csv").open() as f:
        return sorted(
            {row["material"] for row in csv.DictReader(f) if row["stage"] == "eval"}
        )


def inputs(folder, name):
    records = {
        f: h
        for f, h, _ in (
            s.split()
            for s in (DOCS.parent / "bench/validation26.txt").read_text().splitlines()
        )
    }
    pair = [folder / (name + s) for s in ("_nor_gl.png", "_Rough.png")]
    for file in pair:
        if sha(file) != records[file.name]:
            raise ValueError("Changed input " + file.name)
    return pair


def verify_pair(base, trial):
    a, header, chain = payload(base)
    b, descriptor, candidate = payload(trial)
    if (
        a != b
        or header != descriptor
        or candidate[0] != chain[0]
        or list(map(len, chain)) != list(map(len, candidate))
    ):
        raise ValueError("Changed descriptor, level zero or texture budget")
    return sum(c != d for c, d in zip(chain, candidate, strict=True))


def run(a):
    a.output.mkdir(parents=True)
    for name in materials():
        pair = inputs(a.inputs, name)
        base = a.bakes / name / "auto.ktx2"
        with tempfile.TemporaryDirectory(dir=a.output) as tmp:
            output = Path(tmp) / "candidate.ktx2"
            subprocess.run(
                [a.tool, "angular", *pair, str(a.threads), output], check=True
            )
            changed = verify_pair(base, output)
            destination = a.output / (name + ".ktx2")
            output.replace(destination)
            data = {
                "material": name,
                "tool": sha(a.tool),
                "threads": a.threads,
                "inputs": list(map(sha, pair)),
                "single": sha(base),
                "trial": sha(destination),
                "changed_mips": changed,
            }
            (a.output / (name + ".json")).write_text(json.dumps(data))
            print(name, changed, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("tool", "inputs", "bakes", "output"):
        p.add_argument(n, type=Path)
    p.add_argument("--threads", type=int, choices=range(1, 5), default=2)
    run(p.parse_args())
