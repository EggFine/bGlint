"""Two independent CC0 import workloads with actual file edits and an uncached oracle."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(suite, folder):
    names = []
    last_url, archive = None, None
    for line in (ROOT / "bench" / (suite + ".txt")).read_text().splitlines():
        name, digest, url, member = line.split()
        path = args.assets / name
        if not path.exists() and args.download:
            if url != last_url:
                data = subprocess.check_output(
                    ["curl", "--retry", "2", "-fsSL", "--max-time", "120", url]
                )
                last_url = url
                archive = zipfile.ZipFile(io.BytesIO(data)) if member != "-" else None
            raw = archive.read(member) if archive else data
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(url)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if sha(path) != digest:
            raise ValueError(name)
        shutil.copyfile(path, folder / name)
        if name.endswith("_nor_gl.png"):
            names.append(name[:-11])
    assert len(set(names)) == len(names) == 50
    return names


def outputs(folder):
    report = json.loads((folder / "report.json").read_bytes())
    result = {}
    for job in report["jobs"]:
        name = job["name"]
        digests = {}
        for file, record in job["outputs"].items():
            path = folder / file
            assert sha(path) == record["sha256"]
            digests[file] = record["sha256"]
        result[name] = (digests, job["source"])
    return result


def workload(suite, writer):
    root = args.work / suite
    root.mkdir()
    names = inputs(suite, root)
    manifest = root / "jobs.json"
    # Most jobs use inexpensive production box/vMF. Also exercise all special layouts.
    modes = ["box", "vmf"] * 23 + ["ellipse", "dual", "guarded", "radial"]
    jobs = [
        dict(name=n, normal=n + "_nor_gl.png", roughness=n + "_Rough.png", method=m)
        for n, m in zip(names, modes)
    ]
    if args.paired:
        for job in jobs:
            job.update(method="guarded", comparison=True)
    manifest.write_text(json.dumps(dict(schema=1, jobs=jobs)))

    def build(label, prior=None, fail=False):
        dest = root / label
        cmd = [
            sys.executable,
            ROOT / "tools/bglint_batch.py",
            manifest,
            "--cli",
            args.cli,
            "--out",
            dest,
            "--jobs",
            "4",
            "--threads",
            "1",
        ]
        if prior:
            cmd.extend(["--previous", root / prior])
        start = time.perf_counter()
        result = subprocess.run(cmd, capture_output=True)
        elapsed = round(time.perf_counter() - start, 3)
        if fail:
            if not result.returncode or dest.exists():
                raise ValueError("Partial batch published")
            return elapsed
        if result.returncode:
            raise ValueError(result.stderr.decode())
        return elapsed, outputs(dest)

    previous = None
    tables = []
    for label, edits in [("cold", range(50)), ("one", range(1)), ("ten", range(1, 11))]:
        if previous:
            for i in edits:
                # Replace roughness content in place with another licensed roughness map.
                a, b = root / jobs[i]["roughness"], root / jobs[i + 20]["roughness"]
                assert sha(a) != sha(b)
                shutil.copyfile(b, a)
        elapsed, actual = build(label, previous)
        assert set(actual) == set(names)
        rebuilt = {n for n, (_, src) in actual.items() if src == "bake"}
        expected = {names[i] for i in edits}
        tables.append((label, elapsed, actual, expected, rebuilt))
        previous = label
        print(suite, label, len(rebuilt), elapsed, flush=True)
    _, oracle = build("oracle")
    # Independently rebuild the original versions of the eleven edited inputs.
    originals = {}
    if args.paired:
        clean = [
            dict(job, roughness=str((args.assets / job["roughness"]).resolve()))
            for job in jobs[:11]
        ]
        manifest.write_text(json.dumps(dict(schema=1, jobs=clean)))
        _, originals = build("original")
        manifest.write_text(json.dumps(dict(schema=1, jobs=jobs)))
        assert len(originals) == 11
        shutil.rmtree(root / "oracle")
        shutil.rmtree(root / "original")
    for label, elapsed, table, expected, rebuilt in tables:
        # Compare every edited file to a full clean rebuild of the final inputs.
        # Earlier versions of jobs 1..10 still have their cold inputs in stage one.
        wrong = 0
        for i, n in enumerate(names):
            ref = (
                (originals or tables[0][2])
                if (label == "cold" and i <= 10) or (label == "one" and 1 <= i <= 10)
                else oracle
            )
            wrong += table[n][0] != ref[n][0]
            if shutil.which("ktx"):
                for file in table[n][0]:
                    subprocess.run(
                        [
                            "ktx",
                            "validate",
                            "--warnings-as-errors",
                            root / label / file,
                        ],
                        check=True,
                    )
        writer.writerow(
            [
                suite,
                label,
                elapsed,
                len(expected),
                len(rebuilt),
                len(expected - rebuilt),
                len(rebuilt - expected),
                wrong,
            ]
        )
        if wrong or rebuilt != expected:
            raise ValueError(label)
    # Force an error after preflight and check the last published directory.
    bad = root / jobs[0]["normal"]
    original = bad.read_bytes()
    try:
        bad.write_bytes(original[:32])
        elapsed = build("failed", "ten", True)
    finally:
        bad.write_bytes(original)
    if outputs(root / "ten") != tables[-1][2]:
        raise ValueError("Previous batch changed")
    writer.writerow([suite, "rollback", elapsed, 0, 0, 0, 0, 0])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cli", type=Path)
    p.add_argument("assets", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument(
        "--paired",
        action="store_true",
        help="full guarded and counterpart for each job",
    )
    p.add_argument("--download", action="store_true")
    args = p.parse_args()
    args.work.mkdir(parents=True)
    with (args.work / "imports.csv").open("x", newline="", buffering=1) as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "collection phase seconds expected rebuilt missed excess wrong".split()
        )
        for suite in ("ambient23", "polyhaven23"):
            workload(suite, writer)
