"""Verify 2.9–2.12 decisions without downloading files or running a renderer."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import sys
import tempfile

from evidence28 import audit_report, check_batched, check_reviews
from review import history

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "bench"))
import acceptance
from holdout import read, verify
import holdout_report
import light_report

docs = root / "docs"


def must_reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Incomplete evidence was accepted")


def local():
    history()
    check_batched("v29")
    result = acceptance.evaluate({}, acceptance.MESHES, None, False, [], None)
    assert result["studies"]["batch"] == {
        "materials": 100,
        "guarded_radial": 29,
        "candidate_exceeded": 3,
        "selected_exceeded_before_override": 2,
        "manual_overrides": 3,
        "new_checks": 222,
        "reused_checks": 278,
    }
    assert result["studies"]["light"] == {"controls": 72, "adjacent_pairs": 924}
    assert not result["studies"]["defaults_changed"]
    assert result["usage"] == read(docs / "v212/trials.json")
    assert result == read(docs / "v212/local.json")
    assert (
        not result["eligible_for_owner_review"] and result["usage_status"] == "pending"
    )
    assert (
        result["hardware"]["status"] == "pending"
        and result["software"]["physical_pairs"] == 0
    )
    assert result["software"]["historical_pairs_excluded"] == 648
    archived = docs / "v27"
    for kind in acceptance.KINDS:
        must_reject(acceptance.hardware, {kind: archived}, ["plane"], None, False)
        must_reject(
            acceptance.collect,
            archived / "software",
            archived / "software-uv.json",
            archived / "software-vk.csv",
            kind,
            ["plane"],
        )
    must_reject(acceptance.compute, docs / "v212/software-vk.csv", False)
    must_reject(acceptance.hardware, {}, ["plane", "plane"], None, False)
    with (docs / "v29/delivery.csv").open() as f:
        release = list(csv.DictReader(f))
    with (docs / "v29/routing.csv").open() as f:
        history_rows = list(csv.DictReader(f))
    assert len(release) == len(history_rows) == 100
    expected = {(r["suite"], r["material"]): r for r in history_rows}
    assert len(set(r["sha256"] for r in release)) == len(release)
    for row in release:
        old = expected.pop((row["suite"], row["material"]))
        assert (
            old["candidate"] == row["candidate"] and old["selected"] == row["guarded"]
        )
        fallback = old["candidate"] != "pass"
        assert int(row["manual"]) == int(fallback)
        assert row["delivered"] == ("glintSingle" if fallback else old["selected"])
    assert not expected
    print(
        "Rechecked both 50-material workflows, legacy output and software-only limits"
    )


def delivery(parent, suite):
    original = verify.snapshot(parent / "review" / suite / "path")
    previous = verify.snapshot(parent / "review" / suite / "ten")
    folder = parent / "delivery" / suite
    results = []
    for label in ("blocked", "accepted", "faults"):
        doc = verify.snapshot(folder / label)
        assert doc["published"] == (label == "accepted") and doc["policy"] == "block"
        assert (
            doc["tracks"] == original["tracks"]
            and doc["backend"] == original["backend"]
        )
        compare = doc.pop("comparison")
        summary = doc.pop("summary")
        verify.review_report.annotate(doc)
        verify.review_report.changes(doc, previous)
        assert compare == doc["comparison"] and summary == doc["summary"]
        for a, b in zip(original["jobs"], doc["jobs"], strict=True):
            assert a["name"] == b["name"]
            if b["binding"]:
                assert b["binding"] == a["binding"] and b["checks"][0]["reused"]
                assert b["checks"][0]["sha256"] == a["checks"][0]["sha256"]
            else:
                assert label == "faults" and b["status"] == "inconclusive"
        results.append(doc)
        previous = doc
    blocked, accepted, faults = results
    assert (
        blocked["summary"]["strict_blocked"]
        == original["summary"]["candidate_exceeded"]
        > 0
    )
    assert accepted["summary"]["strict_blocked"] == 0
    assert faults["summary"]["incomplete"] == faults["summary"]["strict_blocked"] == 2
    assert sum("lost" in r["events"] for r in faults["comparison"]["rows"]) == 2
    manifest = read(folder / "accepted/layouts.json")
    assert len(manifest) == 50
    for j in accepted["jobs"]:
        name = j["name"]
        assert manifest[name + ".ktx2"] == {
            key: j[key] for key in ("layout", "decoder", "manual_single", "texture")
        }
        yield {
            "suite": suite,
            "material": name,
            "candidate": j["status"],
            "guarded": verify.review_report.DECODERS[j["binding"]["guarded"]],
            "manual": int(j["manual_single"]),
            "delivered": j["decoder"],
            "sha256": j["texture"]["sha256"],
        }


def decisions(work, output):
    rows = [r for suite in ("ambient23", "polyhaven23") for r in delivery(work, suite)]
    with output.open("x", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def package(folder):
    assert folder.is_dir()
    expected = set()
    for line in (folder / "SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split("  ", 1)
        entry = (folder / name).resolve()
        assert entry.is_relative_to(folder.resolve()) and entry not in expected
        assert digest == sha256(entry.read_bytes()).hexdigest(), name
        expected.add(entry)
    assert expected == {
        p.resolve()
        for p in folder.rglob("*")
        if p.is_file() and p != folder / "SHA256SUMS.txt"
    }
    check_reviews(folder, "v29")
    for label in ("check-original", "check-project"):
        audit_report(folder / label)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        decisions(folder, out / "delivery.csv")
        light_report.run(folder / "study", out / "measurements.csv", False)
        light_report.pairs(folder / "study", out / "frame_pairs.csv")
        holdout_report.save(folder, out)
        for phase, file in [
            ("v29", "delivery.csv"),
            ("v210", "measurements.csv"),
            ("v210", "frame_pairs.csv"),
            ("v211", "measures.csv"),
            ("v211", "results.json"),
            ("v211", "cost.json"),
        ]:
            assert (out / file).read_text() == (docs / phase / file).read_text(), file
    print(
        "Reconstructed the release choices, full pixel controls, holdout and paired bootstrap"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path)
    a = p.parse_args()
    local()
    if a.evidence:
        package(a.evidence)
