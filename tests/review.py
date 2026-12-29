"""Regression cases from the two real camera-only verification batches."""

import csv
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import bglint_review as report


def history():
    jobs = []
    with (root / "docs/v29/routing.csv").open() as f:
        for row in csv.DictReader(f):
            layout = (
                report.RADIAL if row["selected"] == "glintRadial" else report.SINGLE
            )
            status = row["candidate"]
            j = dict(
                name=row["material"],
                layout=layout,
                status=status,
                manual_single=False,
                binding=dict(guarded=layout),
                checks=[dict(status=status)],
            )
            assert report.decision(j)["selected_exceeded"] == bool(
                int(row["radial_selected_and_exceeded"])
            )
            jobs.append(j)
    sample = dict(jobs=jobs)
    report.annotate(sample)
    assert sample["summary"] == dict(
        materials=100,
        guarded_radial=29,
        selected_radial=29,
        candidate_exceeded=3,
        selected_exceeded=2,
        incomplete=0,
        strict_blocked=3,
    )
    assert {j["name"] for j in jobs if j["decision"]["selected_exceeded"]} == {
        "painted_brick",
        "PavingStones006",
    }
    assert {
        j["name"]
        for j in jobs
        if j["decision"]["radial_exceeded"] and not j["decision"]["selected_exceeded"]
    } == {"Bricks004"}
    for j in jobs:
        if j["status"] == "exceeded":
            j.update(layout=report.SINGLE, manual_single=True)
    report.annotate(sample)
    assert (
        sample["summary"]["selected_exceeded"]
        == sample["summary"]["strict_blocked"]
        == 0
    )
    assert sample["summary"]["candidate_exceeded"] == 3
    assert (
        report.decision(dict(jobs[0], binding=None, layout=None, manual_single=True))[
            "blocked_by"
        ]
        == "unavailable"
    )


if __name__ == "__main__":
    history()
    print("Verified three failed comparisons and two selected radial failures")


def conditions():
    from copy import deepcopy

    run = dict(log_rmse=[1, 2], delta_log_rmse=[3, 4])
    job = dict(
        name="sample",
        checks=[dict(track="a", status="pass", runs=[run])],
        binding={
            "inputs": {},
            "device": {},
            "peak_source": "fit",
            "guarded": report.SINGLE,
        },
        layout=report.SINGLE,
        manual_single=False,
        status="pass",
    )
    data = dict(
        tracks=[dict(name="a", mesh="plane", af=4, repeat=2, samples=64, frames=[])],
        backend=dict(cli="a"),
        jobs=[job],
        published=True,
    )
    for section, fields in [
        ("backend", ("cli", "studio", "shader", "repeats", "validator", "browser")),
        ("tracks", ("mesh", "af", "repeat", "samples", "frames")),
        ("binding", ("device", "inputs", "options", "peak_source", "guarded")),
    ]:
        for field in fields:
            changed = deepcopy(data)
            part = {
                "backend": changed["backend"],
                "tracks": changed["tracks"][0],
                "binding": changed["jobs"][0]["binding"],
            }[section]
            part[field] = "changed"
            report.changes(changed, data)
            row = changed["comparison"]["rows"][0]
            assert row["changed"] == [field] and row["delta"] is None
    fresh = deepcopy(data)
    fresh["jobs"][0]["checks"][0].update(status="exceeded")
    fresh["jobs"][0]["checks"][0]["runs"][0]["log_rmse"][1] += 1
    report.changes(fresh, data)
    row = fresh["comparison"]["rows"][0]
    assert row["events"] == ["new_failure"] and row["delta"]["log_rmse"] == [0, 1]
    old = deepcopy(data)
    old["jobs"][0]["name"] = "removed"
    report.changes(fresh, old)
    assert [r["events"] for r in fresh["comparison"]["rows"]] == [
        ["removed_material"],
        ["new_material"],
    ]


if __name__ == "__main__":
    conditions()
