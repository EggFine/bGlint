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
