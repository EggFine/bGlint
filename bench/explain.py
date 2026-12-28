"""Export 2.1 guard votes and replay the 27 frozen 2.0 choices from CLI reports."""

from pathlib import Path
import argparse
import csv
import json


def explain(folder):
    with (Path(__file__).resolve().parents[1] / "docs/v2/choices.csv").open() as f:
        for row in csv.DictReader(f):
            name = row["material"]
            path = folder / name / "guarded.json"
            data = json.loads(
                (path if path.exists() else folder / (name + ".json")).read_bytes()
            )
            s = data["inspection"]
            if s["use_radial"] != (row["choice"] == "radial") or [
                s["risky"],
                s["legacy_risky"],
            ] != [int(row["risky"]), int(row["legacy"])]:
                raise ValueError(f"Routing changed for {name}")
            p = s["probes"][s["worst_probe"]]
            checks = {
                **{label: item["accepted"] for label, item in zip("AB", s["passes"])},
                **s["checks"],
            }
            if all(checks.values()) != s["use_radial"]:
                raise ValueError("Inconsistent votes")
            yield [
                name,
                row["choice"],
                *("yes" if v else "no" for v in list(checks.values())[:2]),
                s["legacy_risky"],
                s["risky"],
                " ".join(k for k, v in checks.items() if not v),
                *(
                    round(100 * (1 - s[k][1] / s[k][0]), 4) if s[k][0] else ""
                    for k in ("highlight", "motion")
                ),
                p["aspect"],
                p["bearing"],
                p["view"],
                p["light"],
                p["lod"],
                *p["uv"],
            ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = list(explain(args.folder))
    with args.output.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "material choice A B legacy risks veto highlight_gain motion_gain af bearing view light lod u v".split()
        )
        writer.writerows(rows)
