"""Bundle measured direct-light, HDR and block results for offline inspection."""

import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def render():
    def read(name):
        with (HERE.parent / "docs" / name).open(encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    runs = [
        [
            r
            for r in read("v10/radial.csv")
            if r["samples"] == "64" and r["light"] in ("32", "-148")
        ],
        read("v10/held.csv"),
        read("v2/fresh.csv"),
    ]
    choices = {r["material"]: r["choice"] for r in read("v2/choices.csv")}
    assert len(choices) == 27 and list(map(len, runs)) == [66, 80, 80]
    rows = []
    for group, data in enumerate(runs):
        for r in data:
            values = [
                float(r[k])
                for k in ("auto_log", "test_log", "auto_delta", "test_delta")
            ]
            rows.append(
                [
                    group,
                    r["material"],
                    r["mesh"],
                    int(r["af"]),
                    int(r["light"]),
                    choices[r["material"]] == "radial",
                    *values,
                ]
            )
    bundle = dict(
        rows=rows,
        blocks=read("v2/block-levels.csv"),
        sky=read("v23/hdr.csv"),
        prospective=read("v22/paths.csv"),
        votes=read("v22/choices.csv"),
    )
    data = json.dumps(bundle, separators=(",", ":")).replace("</", "<\\/")
    return (
        (HERE / "validation.html").read_text(encoding="utf-8").replace("@@data@@", data)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    with args.out.open("x", encoding="utf-8") as f:
        f.write(render())
