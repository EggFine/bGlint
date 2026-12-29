"""Replay a completed 2.9 workload. Exercise the strict gate in a disposable local directory."""

import argparse
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import bglint_verify as verify


def delivery(work, html, suite, out, chromium):
    root = work / suite
    baseline = root / "verify-ten"
    reference = root / "verify-path"
    original = verify.snapshot(reference)
    batch = root / "ten"
    with (ROOT / "docs/v29/routing.csv").open() as f:
        expected = {r["material"]: r for r in csv.DictReader(f) if r["suite"] == suite}
    assert len(original["jobs"]) == len(expected) == 50
    rejected = []
    for j in original["jobs"]:
        record = expected[j["name"]]
        assert record["candidate"] == j["status"] and record["selected"] == j["decoder"]
        if j["status"] != "pass":
            rejected.append(j["name"])
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        scratch = Path(tmp)

        def review(label, inputs, previous, singles, ok, base):
            folder = scratch / label
            cmd = [
                sys.executable,
                ROOT / "tools/bglint_verify.py",
                inputs,
                "--html",
                html,
                "--paths",
                work / "pan.json",
                "--software",
                "--policy",
                "block",
                "--previous",
                previous,
                "--baseline",
                base,
                "--out",
                folder,
            ]
            if chromium:
                cmd.extend(["--chromium", chromium])
            for n in singles:
                cmd.extend(["--single", n])
            res = subprocess.run(cmd, stdout=subprocess.DEVNULL)
            assert res.returncode == (0 if ok else 2)
            doc = verify.snapshot(folder)
            assert doc["published"] == ok and (folder / "release").exists() == ok
            for j, prior in zip(doc["jobs"], original["jobs"], strict=True):
                assert j["name"] == prior["name"]
                if j["binding"]:
                    c = j["checks"][0]
                    assert c["reused"] and c["sha256"] == prior["checks"][0]["sha256"]
                    assert j["status"] == prior["status"] and j["manual_single"] == (
                        j["name"] in singles
                    )
            dest = out / label
            dest.mkdir()
            for p in folder.iterdir():
                if p.is_file():
                    shutil.copyfile(p, dest / p.name)
            return folder, doc

        blocked, denied = review("blocked", batch, reference, [], False, baseline)
        assert denied["summary"]["strict_blocked"] == len(rejected)
        accepted, good = review("accepted", batch, blocked, rejected, True, blocked)
        release = accepted / "release"
        index = release / "layouts.json"
        shutil.copyfile(index, out / "accepted/layouts.json")
        manifest = json.loads(index.read_bytes())
        assert len(manifest) == 50 and len(list(release.iterdir())) == 51
        for j in good["jobs"]:
            file = j["name"] + ".ktx2"
            entry = manifest[file]
            assert entry == {
                k: j[k] for k in ("decoder", "layout", "texture", "manual_single")
            }
            assert verify.check_ktx(
                release / file, entry["texture"], entry["layout"]
            ) == [1024, 1024]

        def fingerprint():
            return {
                p.relative_to(accepted): verify.content(p)
                for p in accepted.rglob("*")
                if p.is_file()
            }

        before = fingerprint()
        damaged = scratch / "damaged"
        damaged.mkdir()
        # Never touch the original texture or a hard link to it.
        missing = rejected[0] + ".ktx2"
        bad = next(
            p.name
            for p in sorted(batch.glob("*-second.ktx2"))
            if p.name != rejected[0] + "-second.ktx2"
        )
        for p in batch.iterdir():
            if p.name == bad:
                (damaged / bad).write_bytes(b"invalid KTX")
            elif p.name != missing:
                (damaged / p.name).hardlink_to(p)
        _, failed = review("faults", damaged, accepted, rejected, False, accepted)
        assert failed["comparison"]["baseline"] == "published"
        assert (
            failed["summary"]["incomplete"] == failed["summary"]["strict_blocked"] == 2
        )
        assert fingerprint() == before
        print(
            suite,
            "50 checked, overrides",
            rejected,
            "missing and truncated inputs blocked. Last good directory unchanged.",
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("html", type=Path)
    p.add_argument("suite", choices=("ambient23", "polyhaven23"))
    p.add_argument("out", type=Path)
    p.add_argument("--chromium")
    a = p.parse_args()
    delivery(a.work, a.html, a.suite, a.out, a.chromium)
