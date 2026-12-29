"""Audit committed measurements. No rendering or network needed."""

import argparse
import csv
import json
import sys
import tempfile
from collections import Counter
from hashlib import sha256
from pathlib import Path

root = Path(__file__).resolve().parents[1]
docs = root / "docs"
sys.path.insert(0, str(root / "bench"))
from device_report import collect
from motion_report import extract, read
from timing_report import merge

sys.path.insert(0, str(root / "tools"))
import bglint_verify as verify


def rows(file):
    with (docs / file).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def check_outputs():
    replay = rows("v28/replay.csv")
    assert (
        len(replay) == 27
        and sum(int(r["identical_mip_payloads"]) for r in replay) == 297
    )
    for data, baseline in zip(replay, rows("v2/choices.csv"), strict=True):
        assert data["material"] == baseline["material"]
        assert data["layout"] == (
            verify.RADIAL if baseline["choice"] == "radial" else verify.SINGLE
        )
        assert int(data["probes"]) == 96 and int(data["identical_mip_payloads"]) == 11
    expected = rows("v24/compatibility.csv")
    for file in ("v28/compatibility.csv", "v28/since24.csv"):
        data = rows(file)
        assert len(data) == len(expected) == 22
        assert len({(r["method"], r["layout"], r["flags"]) for r in data}) == 18
        base = "2.4.0" if file.endswith("since24.csv") else "2.0.0"
        assert all((r["old"], r["new"]) == (base, "2.8.0") for r in data)
        for old, new in zip(expected, data):
            assert all(new[k] == v for k, v in old.items() if k not in ("old", "new"))


def check_batched(version):
    bakes = rows(version + "/imports.csv")
    reviews = rows(version + "/motion.csv")
    assert len(bakes) == 8 and len(reviews) == 10
    for suite in ("ambient23", "polyhaven23"):
        entries = [r for r in bakes if r["collection"] == suite]
        assert [r["phase"] for r in entries] == ["cold", "one", "ten", "rollback"]
        for r, n in zip(entries, (50, 1, 10, 0)):
            assert int(r["expected"]) == int(r["rebuilt"]) == n
            assert not any(int(r[k]) for k in ("wrong", "excess", "missed"))
        checks = [r for r in reviews if r["suite"] == suite]
        assert [r["phase"] for r in checks] == ["cold", "one", "ten", "path", "warm"]
        for r, n, m in zip(checks, (50, 1, 10, 0, 0), (50, 1, 10, 50, 0)):
            assert int(r["rebaked"]) == n and int(r["measured"]) == m
            assert (
                int(r["wrong"]) == int(r["inconclusive"]) == 0
                and int(r["reused"]) + m == 50
            )
            assert int(r["pass"]) + int(r["exceeded"]) == 50
        assert checks[-1]["pass"] == checks[-2]["pass"]


def check_imports():
    check_batched("v26")
    k = json.loads((docs / "v26/4k.json").read_bytes())
    assert len(k["checks"]) == 3
    for c in k["checks"]:
        assert c["runs"][0]["texture_size"] == [4096, 4096]
        assert len(c["runs"]) == 2 and c["runs"][0] == c["runs"][1]


def check_device():
    folder = docs / "v27"
    files = folder / "software"
    actual = collect(
        files,
        folder / "software-uv.json",
        folder / "software-vk.csv",
        "software",
        ["plane"],
    )
    saved = json.loads((folder / "control.json").read_bytes())
    assert actual == saved and not actual["groups"]
    assert actual["launches"] == 27 and actual["measurements"] == 648
    assert (
        len(
            merge([p for p in files.glob("*.json") if p.name != "summary.json"])[
                "rejected"
            ]
        )
        == 27
    )


def check_selection():
    paths, choices = read()
    assert len(paths) == 288 and len(choices) == 24
    assert sum(d["guarded"] for d in choices.values()) == 9
    assert not any(d["checked"] for d in choices.values())
    failed = [
        p
        for p in paths
        if p["status"] == "exceeded" and choices[p["material"]]["guarded"]
    ]
    assert len(failed) == 9 and {p["motion"] for p in failed} == {"light"}
    summary = json.loads((docs / "v26/results.json").read_bytes())
    assert summary["materials"] == choices and not summary["superiority"]
    for kind, entries in summary["by_motion"].items():
        group = [r for r in paths if kind == "all" or r["motion"] == kind]
        for method, row in entries.items():
            for key in ("log", "delta"):
                scores = [
                    r[
                        ("radial_" if choices[r["material"]][method] else "single_")
                        + key
                    ]
                    for r in group
                ]
                assert abs(row[key]["mean_rmse"] - sum(scores) / len(group)) < 1e-13


def audit_report(path):
    doc = json.loads((path / "report.json").read_bytes())
    backend = doc["backend"]
    assert doc["schema"] == verify.VERSION and backend["repeats"] == 2
    assert backend["software_requested"] is True
    for job in doc["jobs"]:
        binding = job["binding"]
        for check, track in zip(job["checks"], doc["tracks"], strict=True):
            assert check["key"] == verify.digest([backend, binding, track])
            assert check["track"] == track["name"]
            runs = check["runs"]
            assert verify.digest(runs) == check["sha256"]
            assert verify.assess(runs, track, 2) == (check["status"], None)
            assert all(
                r["renderer"] == binding["device"]["renderer"]
                and r["left"] == binding["peak_source"]
                and r["right"] == "radial"
                for r in runs
            )
        failed = any(c["status"] == "exceeded" for c in job["checks"])
        assert job["status"] == ("exceeded" if failed else "pass")
        layout = verify.SINGLE if job["manual_single"] else binding["guarded"]
        assert job["layout"] == layout
        assert (
            job["decoder"]
            == {verify.SINGLE: "glintSingle", verify.RADIAL: "glintRadial"}[layout]
        )
        if not failed or job["manual_single"]:
            suffix = ".ktx2" if layout == binding["guarded"] else "-second.ktx2"
            assert job["texture"] == binding["outputs"][job["name"] + suffix]
    assert doc["published"] == (
        doc["policy"] == "block"
        and all(j["manual_single"] or j["status"] == "pass" for j in doc["jobs"])
    )
    return doc


def check_reviews(folder, version):
    review = folder / "review"
    prior = {}
    for row in rows(version + "/motion.csv"):
        suite, phase = row["suite"], row["phase"]
        doc = audit_report(review / suite / phase)
        assert (
            len(doc["jobs"]) == 50 and len(doc["tracks"]) == 1 and not doc["published"]
        )
        assert doc["policy"] == "report"
        stage = "ten" if phase in ("path", "warm") else phase
        batch = json.loads(
            (folder / "bakes" / suite / stage / "report.json").read_bytes()
        )
        assert doc["backend"]["cli"] == batch["cli_sha256"]
        manifest = {j["name"]: j for j in batch["jobs"]}
        statuses = Counter(j["status"] for j in doc["jobs"])
        assert (statuses["pass"], statuses["exceeded"]) == (
            int(row["pass"]),
            int(row["exceeded"]),
        )
        fresh = 0
        for job in doc["jobs"]:
            name = job["name"]
            source = manifest[name]
            for key in ("key", "inputs", "options", "outputs"):
                assert job["binding"][key] == source[key]
            assert job["binding"]["guarded"] == source["bake"]["layout"]
            (current,) = job["checks"]
            cached = phase == "warm" or (
                phase in ("one", "ten") and source["source"] != "bake"
            )
            assert current["reused"] is cached
            if cached:
                assert prior[suite, name] == (current["key"], current["sha256"])
            else:
                fresh += 1
            prior[suite, name] = (current["key"], current["sha256"])
        assert fresh == int(row["measured"])


def check_archive(folder):
    """Recalculate measurements from raw records in the optional evidence download."""
    sums = (folder / "SHA256SUMS.txt").read_text(encoding="utf-8")
    for line in sums.splitlines():
        expected, relative = line.split("  ", 1)
        path = (folder / relative).resolve()
        assert path.is_relative_to(folder.resolve())
        assert sha256(path.read_bytes()).hexdigest() == expected
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / "measurements.csv"
        extract(folder / "held", fresh)
        assert fresh.read_text() == (docs / "v26/measures.csv").read_text()

    check_reviews(folder, "v26")
    review = folder / "review"
    stopped = audit_report(review / "stopped")
    override = audit_report(review / "override")
    assert not stopped["published"] and override["published"]
    (before,) = stopped["jobs"]
    (after,) = override["jobs"]
    assert before["status"] == "exceeded" and before["checks"] == after["checks"]
    assert after["manual_single"] and after["decoder"] == "glintSingle"
    layouts = json.loads((review / "override/layouts.json").read_bytes())
    assert layouts[after["name"] + ".ktx2"] == {
        key: after[key] for key in ("decoder", "layout", "texture", "manual_single")
    }
    report = audit_report(review / "verify4k")
    (large,) = report["jobs"]
    compact = json.loads((docs / "v26/4k.json").read_bytes())
    assert compact["backend"] == report["backend"]
    assert all(compact[k] == large[k] for k in ("binding", "status"))
    for brief, raw in zip(compact["checks"], large["checks"], strict=True):
        assert (brief["name"], brief["status"]) == (raw["track"], raw["status"])
        for row, run in zip(brief["runs"], raw["runs"], strict=True):
            assert all(value == run[k] for k, value in row.items())

    cold, warm, recovered = [
        audit_report(review / "cache" / variant)
        for variant in ("review", "cached", "rebuild")
    ]
    for doc, expected in zip(
        (cold, warm, recovered), ([False] * 3, [True] * 3, [True, False, True])
    ):
        checks = [j["checks"][0] for j in doc["jobs"]]
        assert [c["reused"] for c in checks] == expected
        assert [c["sha256"] for c in checks] == [
            j["checks"][0]["sha256"] for j in cold["jobs"]
        ]
    print("Recomputed the raw motion evidence and checked cache recovery and fallback")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence", type=Path, help="Extracted optional evidence package"
    )
    args = parser.parse_args()
    check_selection()
    check_imports()
    check_outputs()
    check_device()
    if args.evidence:
        check_archive(args.evidence)
    print("Verified 2.8 evidence, including separate software controls")
