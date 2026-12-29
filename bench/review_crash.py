"""Exercise abrupt verifier exits during real Chromium measurements between trajectories on an ambient23 cold batch."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import bglint_verify as v


def crash(k):
    # Test-side fault injection only. Exit after the full repeated record has
    # been flushed and renamed, before the formal batch output can exist.
    save = v.checkpoint

    def interrupted(*a):
        nonlocal k
        save(*a)
        k -= 1
        if k == 0:
            os._exit(42)

    v.checkpoint = interrupted
    return v.main()


def report(work, studio, chromium, out):
    batch = work / "ambient23" / "cold"
    raw = json.loads((batch / "report.json").read_bytes())
    jobs = {j["name"]: j for j in raw["jobs"]}
    raw["jobs"] = [jobs[k] for k in ("Bricks004", "Wood001")]
    camera, pan = [
        json.loads((work / (k + ".json")).read_bytes())["tracks"][0]
        for k in ("camera", "pan")
    ]
    pan["name"] = "second-camera"
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        root = Path(temp)
        pairs = root / "pairs"
        pairs.mkdir()
        for job in raw["jobs"]:
            for name in job["outputs"]:
                shutil.copyfile(batch / name, pairs / name)
        (pairs / "report.json").write_text(json.dumps(raw))
        paths = root / "paths.json"
        paths.write_text(
            json.dumps({"schema": "bglint-motion-1", "tracks": [camera, pan]})
        )
        store = root / "saved"
        cmd = [
            pairs,
            "--software",
            "--chromium",
            chromium,
            "--html",
            studio,
            "--paths",
            paths,
        ]
        tool = [sys.executable, ROOT / "tools/bglint_verify.py", *cmd]
        strict = ["--policy", "block"]
        resume = ["--resume", store]

        def execute(label, *args, expected=0):
            target = root / label
            proc = subprocess.run(
                [*tool, *strict, "--out", target, *args],
                stdout=subprocess.PIPE,
                check=False,
            )
            assert proc.returncode == expected, (label, proc.stdout)
            doc = v.snapshot(target)
            assert doc["published"] == (expected == 0) == (target / "release").is_dir()
            assert all(j["status"] != "inconclusive" for j in doc["jobs"])
            shutil.copyfile(target / "report.json", out / (label + ".json"))
            return doc

        def evidence(d):
            return [
                (j["name"], j["layout"], c["key"], c["sha256"], c["status"])
                for j in d["jobs"]
                for c in j["checks"]
            ]

        def changed(d):
            return sum(not c["reused"] for j in d["jobs"] for c in j["checks"])

        def fingerprints():
            return {
                f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                for f in (root / "success/release").iterdir()
            }

        good = execute("success", "--single", "*")
        before = fingerprints()
        assert changed(good) == 4
        staged = root / "continued"
        interruption = subprocess.run(
            [
                sys.executable,
                __file__,
                "--crash",
                "2",
                *cmd,
                *strict,
                *resume,
                "--single",
                "*",
                "--out",
                staged,
            ],
            check=False,
        )
        assert (
            interruption.returncode == 42
            and not staged.exists()
            and len(list(v.records(store))) == 2
        )

        def preview(offline):
            plan = json.loads(
                subprocess.check_output(
                    [*tool, *resume, "--plan", *(["--offline"] if offline else [])]
                )
            )
            (out / ("offline.json" if offline else "plan.json")).write_text(
                json.dumps(plan, indent=2)
            )
            return plan["measurements"]

        assert preview(True) == [2, 4] and preview(False) == [2, 2]
        resumed = execute("continued", *resume, expected=2)
        assert changed(resumed) == 2 and not any(
            j["manual_single"] for j in resumed["jobs"]
        )
        assert any(
            c["status"] == "exceeded" and c["reused"]
            for c in resumed["jobs"][0]["checks"]
        )
        next(store.glob("*.json")).write_bytes(b"{")
        recovered = execute("repaired", *resume, "--single", "*")
        assert changed(recovered) == 1 and evidence(good) == evidence(recovered)
        assert before == {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in (root / "repaired/release").iterdir()
        }
        assert [r[2:] for r in evidence(good)] == [r[2:] for r in evidence(resumed)]
        (pairs / "Wood001-second.ktx2").write_bytes(b"truncated")
        failed = root / "failed"
        rc = subprocess.run(
            [*tool, *strict, "--out", failed, *resume, "--single", "*"], check=False
        )
        assert rc.returncode == 2 and not (failed / "release").exists()
        assert (
            v.snapshot(failed)["jobs"][1]["status"] == "inconclusive"
            and before == fingerprints()
        )
        result = {
            "complete": changed(good),
            "saved_before_exit": 2,
            "remeasured": changed(resumed),
            "remeasured_after_corruption": changed(recovered),
            "old_release": before,
            "blocked_after_resume": True,
            "blocked_after_damage": True,
        }
        (out / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
        print(result)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--crash"]:
        del sys.argv[1]
        sys.exit(crash(int(sys.argv.pop(1))))
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "studio", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--chromium", required=True)
    args = p.parse_args()
    report(args.work, args.studio, args.chromium, args.out)
