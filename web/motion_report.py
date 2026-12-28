"""Build an offline, dependency-free explorer for the frozen 2.5 / 2.6 results."""

import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent / "docs"


def render():
    with (DOCS / "v26/measures.csv").open(encoding="utf-8") as f:
        paths = list(csv.DictReader(f))
    report = json.loads((DOCS / "v26/results.json").read_bytes())
    diagnostic = json.loads((DOCS / "v25/ablations.json").read_bytes())
    content = json.dumps(
        dict(paths=paths, results=report, diagnostic=diagnostic),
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
