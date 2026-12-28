"""Reconstruct the result of routing from the two immutable, measured outputs."""

import csv
from pathlib import Path
from guarded import fresh, HELD, names

docs = Path(__file__).resolve().parents[1] / "docs"


def rows(file):
    with (docs / file).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def report(name, data, count):
    assert len(data) == count
    selected = {r["material"] for r in data if choices[r["material"]] == "radial"}
    print(
        name, len(selected), "of", len(set(r["material"] for r in data)), "use radial"
    )
    for guided in [False, True]:

        def value(r, key):
            return float(
                r[
                    ("test_" if not guided or r["material"] in selected else "auto_")
                    + key
                ]
            )

        def change(key):
            return (
                sum(value(r, key) for r in data)
                / sum(float(r["auto_" + key]) for r in data)
                - 1
            ) * 100

        worst = [
            ((value(r, "log") / float(r["auto_log"]) - 1) * 100, r["material"])
            for r in data
        ]
        if guided:
            # Fixed before the fresh set was rendered. Keep it a release check.
            assert change("log") < 0 and change("delta") < 0
            assert max(worst)[0] <= 5
        print(
            "guarded" if guided else "radial",
            len(data),
            "log %.3f%% motion %.3f%%" % (change("log"), change("delta")),
            "over 1%",
            sum(x > 1 for x, _ in worst),
            "worst %.3f%% %s" % max(worst),
        )


choices = {r["material"]: r["choice"] for r in rows("v2/choices.csv")}
assert set(choices) == set(names() + HELD + fresh) and set(choices.values()) == {
    "auto",
    "radial",
}
report(
    "standard",
    [
        r
        for r in rows("v10/radial.csv")
        if r["samples"] == "64" and r["light"] in ("32", "-148")
    ],
    66,
)
report("previous holdout", rows("v10/held.csv"), 80)
report("new", rows("v2/fresh.csv"), 80)
