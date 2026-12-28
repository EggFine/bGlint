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


def grouped():
    from collections import defaultdict
    from directional import TRACKS, SWEEP

    standard = [
        r
        for r in rows("v10/radial.csv")
        if r["samples"] == "64" and r["light"] in ("32", "-148")
    ]
    data = standard + rows("v10/held.csv") + rows("v2/fresh.csv")
    expected = {
        (n, m, a, l)
        for n in choices
        for m, a, l in (TRACKS if n in names() else TRACKS + SWEEP)
    }
    keys = {
        (r["material"], r["mesh"], int(r["af"]), int(r["light"]))
        for r in data
        if r["samples"] == "64"
    }
    if keys != expected or len(keys) != len(data) or len(data) != 226:
        raise ValueError("Missing, duplicated or unexpected trajectory")
    groups = defaultdict(list)
    for r in data:
        for name in ("material", "mesh", "af", "all"):
            groups[name, r.get(name, "all")].append(r)
    for (kind, key), group in sorted(groups.items()):
        for rule in ("guarded", "radial"):

            def trial(r, k):
                return float(
                    r[
                        (
                            "test_"
                            if rule == "radial" or choices[r["material"]] == "radial"
                            else "auto_"
                        )
                        + k
                    ]
                )

            result = []
            for k in ("log", "delta"):
                baseline = [float(r["auto_" + k]) for r in group]
                candidate = [trial(r, k) for r in group]
                result.extend(
                    [
                        round(100 * (1 - sum(candidate) / sum(baseline)), 6),
                        round(
                            max(
                                [0]
                                + [
                                    100 * (v / b - 1)
                                    for v, b in zip(candidate, baseline)
                                ]
                            ),
                            6,
                        ),
                    ]
                )
            yield [kind, key, rule, len(group), *result]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--groups", type=Path)
    args = parser.parse_args()
    table = list(grouped())
    if args.groups:
        with args.groups.open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(
                "group key rule paths highlight_gain worst_highlight motion_gain worst_motion".split()
            )
            writer.writerows(table)
