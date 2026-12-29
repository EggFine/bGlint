"""Build an offline, dependency-free explorer for independent tests and historical controls."""

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent / "docs"


def render():
    with (DOCS / "v26/measures.csv").open(encoding="utf-8") as f:
        paths = list(csv.DictReader(f))
    report = json.loads((DOCS / "v26/results.json").read_bytes())
    diagnostic = json.loads((DOCS / "v25/ablations.json").read_bytes())

    def table(file):
        with (DOCS / file).open(encoding="utf-8") as f:
            return list(csv.DictReader(f))

    current = {
        "sweeps": table("v214/sweeps.csv"),
        "directions": table("v214/directions.csv"),
        "intervals": [
            [
                r[k]
                for k in (
                    "material",
                    "track",
                    "end",
                    "angle_a",
                    "angle_b",
                    "single_t",
                    "radial_t",
                )
            ]
            for r in table("v214/intervals.csv")
        ],
        "flat": next(
            t
            for t in json.loads((DOCS / "v26/paths.json").read_bytes())["tracks"]
            if t["name"] == "light-flat"
        ),
        "held": table("v211/measures.csv"),
        "controls": table("v210/measurements.csv"),
        "edges": table("v210/frame_pairs.csv"),
        "tracks": json.loads((DOCS / "v211/paths.json").read_bytes())["tracks"],
        "study": json.loads((DOCS / "v211/results.json").read_bytes()),
    }
    content = json.dumps(
        {"paths": paths, "results": report, "diagnostic": diagnostic, "current": current},
        separators=(",", ":"),
        allow_nan=False,
    )
    return (
        (HERE / "motion_report.html")
        .read_text(encoding="utf-8")
        .replace("@@records@@", content.replace("</", "<\\/"))
    )


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(render(), encoding="utf-8")
