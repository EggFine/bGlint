"""Offline CLI / Studio agreement, repeat consistency, publication and rollback."""

import argparse
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import bglint_verify as verify


def invalid(data):
    try:
        verify.protocol(data)
    except ValueError:
        return
    raise AssertionError(data)


def rules():
    data = json.loads((root / "examples/motion.json").read_bytes())
    verify.protocol(data)
    for v in (None, 0, 1.5, "4", True):
        bad = deepcopy(data)
        bad["tracks"][0]["af"] = v
        invalid(bad)
    invalid(dict(data, tracks=data["tracks"] * 2))
    t = data["tracks"][0]
    r = {
        "taa": False,
        "resolution": [192, 108],
        "mesh": t["mesh"],
        "repeat": t["repeat"],
        "anisotropy": t["af"],
        "samples_per_pixel": t["samples"],
        "track": t["name"],
        "frames": [],
        "covered": 12 * 100,
        "overlap": 11 * 100,
        "log_rmse": [1, 1.01],
        "delta_log_rmse": [0, 0],
        "motion": {"status": "pass"},
    }
    for i, (x, y, z) in enumerate(t["frames"]):
        r["frames"].append(
            {
                "yaw": x,
                "pitch": y,
                "light_degrees": z,
                "pixels": 100,
                "overlap": 100 if i else 0,
                "rmse": [1, 1.01],
                "delta_rmse": [0, 0] if i else None,
            }
        )
    assert verify.score(r, t) == "pass"
    assert verify.assess([r], t, 2)[0] == "inconclusive"
    bad = deepcopy(r)
    bad["frames"][2]["overlap"] = 1
    assert verify.assess([bad, bad], t, 2)[1] == "Insufficient overlap"
    bad = deepcopy(r)
    bad["frames"][1]["rmse"][0] = float("nan")
    assert verify.assess([bad, bad], t, 2)[0] == "inconclusive"
    bad = deepcopy(r)
    for f in bad["frames"]:
        f["rmse"] = [1, 1]
    bad["log_rmse"] = [1, 1]
    assert verify.assess([r, bad], t, 2)[1] == "Unstable repeats"
    for f in bad["frames"][1:]:
        f["delta_rmse"] = [0, 1e-9]
    bad["delta_log_rmse"] = [0, 1e-9]
    bad["motion"]["status"] = "exceeded"
    assert verify.assess([bad, bad], t, 2)[0] == "exceeded"
    assert verify.assess([r, bad], t, 2)[1] == "Unstable verdict"


def integration(args, folder):
    batch = folder / "pairs"
    subprocess.run(
        [
            sys.executable,
            root / "tools/bglint_batch.py",
            root / "examples/verify.json",
            "--cli",
            args.cli,
            "--out",
            batch,
        ],
        check=True,
    )
    paths = folder / "path.json"
    d = json.loads((root / "examples/motion.json").read_bytes())
    d["tracks"] = d["tracks"][:1]
    paths.write_text(json.dumps(d))

    def check(label, *flags, code=0):
        out = folder / label
        cmd = [
            sys.executable,
            root / "tools/bglint_verify.py",
            batch,
            "--html",
            args.html,
            "--paths",
            paths,
            "--out",
            out,
            "--software",
            "--chromium",
            args.chromium,
            *flags,
        ]
        assert subprocess.run(cmd, check=False).returncode == code
        assert "RMSE" in (out / "report.html").read_text(encoding="utf-8")
        return json.loads((out / "report.json").read_bytes())["jobs"][0]

    store = folder / "progress"

    def plan(*options):
        cmd = [
            sys.executable,
            root / "tools/bglint_verify.py",
            batch,
            "--html",
            args.html,
            "--paths",
            paths,
            "--software",
            "--chromium",
            args.chromium,
            "--resume",
            store,
            "--plan",
            *options,
        ]
        before = {f: verify.content(f) for f in store.glob("*")}
        result = json.loads(subprocess.check_output(cmd))
        assert before == {f: verify.content(f) for f in store.glob("*")}
        return result

    assert plan("--offline")["measurements"] == [1, 1] and not store.exists()
    first = check("review", "--resume", store)
    assert plan("--offline")["measurements"] == [0, 1]
    assert plan("--offline", "--repeats", "3")["measurements"] == [1, 1]
    assert plan()["counts"]["reuse"] == 1
    restored = check("restored", "--resume", store)
    assert restored["checks"][0]["reused"]
    assert not restored["manual_single"]
    next(store.glob("*.json")).write_bytes(b"[")
    recovered = check("recovered", "--resume", store)
    assert not recovered["checks"][0]["reused"]
    assert recovered["checks"][0]["sha256"] == first["checks"][0]["sha256"]
    assert first["status"] in ("pass", "exceeded")
    assert not (folder / "review/release").exists() and not first["checks"][0]["reused"]

    class DeviceOnly:
        def evaluate(self, code):
            # Any material upload on a subsequent full hit is a regression.
            assert code == "Scene.device()"
            return first["binding"]["device"]

    args.batch, args.repeats = batch, 2
    metadata = json.loads((batch / "report.json").read_bytes())["jobs"][0]
    previous = json.loads((folder / "review/report.json").read_bytes())
    binding, checks, _ = verify.review(
        DeviceOnly(),
        previous["backend"],
        args,
        metadata,
        previous["tracks"],
        verify.load_cache(folder / "review"),
        initialized=True,
    )
    assert binding == first["binding"] and checks[0]["reused"]
    prior = ["--previous", folder / "review", "--policy", "block"]
    picked = check("safe", *prior, "--single", "waves")
    assert picked["decoder"] == "glintSingle" and picked["checks"][0]["reused"]
    safe = folder / "safe/release/waves.ktx2"
    assert verify.content(safe) == picked["texture"]
    d["tracks"][0]["frames"][0][0] += 0.1
    paths.write_text(json.dumps(d))
    fresh = check(
        "changed", "--previous", folder / "review", "--baseline", folder / "safe"
    )
    assert (
        not fresh["checks"][0]["reused"]
        and first["checks"][0]["key"] != fresh["checks"][0]["key"]
    )
    (batch / "waves-second.ktx2").write_bytes(b"broken")
    broken = check("bad", *prior, code=2)
    assert broken["status"] == "inconclusive" and not (folder / "bad/release").exists()
    assert verify.content(safe) == picked["texture"]

    def compare(name, current, baseline=None, expected=0):
        cmd = [
            sys.executable,
            root / "tools/bglint_verify.py",
            folder / current,
            "--out",
            folder / name,
            "--summarize",
        ]
        if baseline:
            cmd += ["--baseline", folder / baseline]
        assert (
            subprocess.run(cmd, capture_output=True, check=False).returncode == expected
        )
        assert not (folder / name / "release").exists()
        if expected:
            assert not (folder / name).exists()
            return
        copy = verify.snapshot(folder / name)
        assert copy["offline_summary"] and not copy["published"]
        assert (
            json.loads((folder / name / "motion.json").read_bytes())["tracks"]
            == copy["tracks"]
        )
        assert "data:application/json;base64," in (
            folder / name / "report.html"
        ).read_text(encoding="utf-8")
        return copy["comparison"]

    assert compare("plain", "review")["baseline"] is None
    same = compare("comparison", "review", "safe")
    assert same["baseline"] == "published" and "override" in same["rows"][0]["events"]
    assert same["rows"][0]["delta"]["log_rmse"] == [0, 0]
    changed = compare("compare-edits", "changed", "review")["rows"][0]
    assert "frames" in changed["changed"] and changed["delta"] is None
    lost = compare("loss", "bad", "review")["rows"][0]
    assert "lost" in lost["events"] and lost["delta"] is None
    previous["jobs"][0]["checks"][0]["runs"][0]["frames"][0]["pixels"] += 1
    (folder / "damaged.json").write_text(json.dumps(previous))
    compare("invalid", "review", "damaged.json", 1)
    assert verify.content(safe) == picked["texture"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--html", type=Path)
    p.add_argument("--cli", type=Path)
    p.add_argument("--chromium")
    args = p.parse_args()
    rules()
    if args.html:
        with tempfile.TemporaryDirectory() as tmp:
            integration(args, Path(tmp))
    print("Motion review checks passed")
