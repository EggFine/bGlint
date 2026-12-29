"""Recompute 2.14 admission from the checked-in tables without a graphics device."""

import csv
import json
from collections import Counter, defaultdict
from math import isclose, isfinite, sqrt

from sweep_protocol import DOCS, manifest, path_for, variants


def require(cond, where):
    if not cond:
        raise ValueError(str(where))


def read(root, file):
    with (root / file).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def unique(rows, keys):
    result = {}
    for r in rows:
        index = tuple(r[k] for k in keys)
        require(index not in result, ("Duplicate", index))
        result[index] = r
    return result


def same(a, b):
    require(isclose(float(a), float(b), abs_tol=1e-9, rel_tol=0), (a, b))


def numbers(r, keys):
    values = [float(r[k]) for k in keys.split()]
    require(all(isfinite(x) and x >= 0 for x in values), r)
    return values


def assess(folder):
    panels = manifest()
    require(
        Counter((r["cohort"], r["group"]) for r in panels)
        == {
            ("2.6", "primary"): 2,
            ("2.6", "failure"): 7,
            ("2.11", "failure"): 6,
            ("2.6", "control"): 10,
            ("2.11", "control"): 6,
        },
        "Wrong panel",
    )
    explicit = unique(read(folder, "explicit.csv"), ["material", "lod", "motion"])
    maximum = 0
    records = unique(read(folder, "sweeps.csv"), ["material", "track"])
    decisions = unique(read(folder, "directions.csv"), ["material"])
    intervals = defaultdict(list)
    for r in read(folder, "intervals.csv"):
        intervals[r["material"], r["track"]].append(r)
    selected = Counter()
    controls = Counter()
    triggered = Counter()
    exposed = 0
    actual_exceeded = Counter()
    fields = "single_h radial_h single_t radial_t"

    def check_record(name, key, n):
        row = records.pop((name, key))
        edges = intervals.pop((name, key))
        require(len(edges) == int(row["poses"]) - 1 == 11 * n, (name, key))
        h, r, t, u = numbers(row, fields)
        require(row["exceeded"] == str(int(r > 1.01 * h or u > 1.01 * t)), name)
        require(
            int(row["covered"]) >= 64 * len(edges)
            and int(row["overlap"]) == sum(int(p["overlap"]) for p in edges),
            name,
        )
        diffs = []
        for i, p in enumerate(edges, 1):
            require(
                int(p["start"]) == i
                and int(p["end"]) == i + 1
                and int(p["overlap"]) >= 64,
                name,
            )
            a, b = numbers(p, "single_t radial_t")
            same(
                float(p["cross"]) + float(p["squared"]),
                int(p["overlap"]) * (b * b - a * a),
            )
            diffs.append(b - a)
        for metric in ("single_t", "radial_t"):
            same(
                sqrt(
                    sum(float(p[metric]) ** 2 * int(p["overlap"]) for p in edges)
                    / int(row["overlap"])
                ),
                row[metric],
            )
        end = int(row["worst_end"])
        require(2 <= end <= len(edges) + 1, name)
        same(diffs[end - 2], max(diffs))
        return row, edges

    for info in panels:
        name = info["material"]
        cohort = info["cohort"]
        for lod in ("1.5", "3.25"):
            for motion in ("light", "uv"):
                r = explicit.pop((name, lod, motion))
                require(int(r["samples"]) == 192, name)
                numbers(r, fields)
                maximum = max(
                    maximum, *numbers(r, "single_max radial_max reference_max")
                )
        require(maximum <= 1e-4, "Failed explicit readback")
        base = path_for(info)["name"]
        matches = {}
        for factor, tracks in variants(info):
            for track in tracks:
                key = track["name"]
                row, edges = check_record(name, key, factor)
                require(
                    (row["mesh"], int(row["af"]), int(row["samples"]))
                    == (track["mesh"], track["af"], track["samples"]),
                    name,
                )
                for i, p in enumerate(edges):
                    k = i // factor
                    a, b = [pose[2] for pose in track["frames"][k : k + 2]]
                    same(p["angle_a"], a + (b - a) * (i % factor) / factor)
                    same(p["angle_b"], a + (b - a) * (i % factor + 1) / factor)
                h, r, t, u = numbers(row, fields)
                mh, vh = numbers(row, "mean_only_h varying_only_h")
                same(h * h + r * r, mh * mh + vh * vh)
                direction = mh < h and vh > h and u > t
                require(row["direction"] == str(int(direction)), name)
                if key in (base, "reverse"):
                    for metric in fields.split():
                        same(row[metric], info[metric])
                if key == "static":
                    require(t == u == 0, name)
                if key in (base, "taps"):
                    matches[key] = direction
                    actual_exceeded[key] += int(row["exceeded"])
        both = matches[base] and matches["taps"]
        d = decisions.pop((name,))
        require(
            (d["group"], d["cohort"]) == (info["group"], cohort)
            and [int(d[k]) for k in ("at64", "at256", "both")]
            == [matches[base], matches["taps"], both],
            name,
        )
        if info["group"] == "control":
            controls[cohort] += both
        else:
            selected[cohort] += both
            exposed += both and info["group"] == "primary"
            triggered[cohort] += 1
    old, _ = check_record("wall_bricks_plaster", "old1", 1)
    historical = next(
        r for r in read(DOCS / "v210", "measurements.csv") if r["track"] == "old1"
    )
    for k in fields.split():
        same(old[k], historical[k])
    require(old["exceeded"] == "1" and not old["direction"], "Lost old1")
    require(
        not (decisions or explicit or records or intervals), "Extra or unpaired records"
    )
    return {
        "historical_failures": dict(triggered),
        "matched": dict(selected),
        "motivating_cases": exposed,
        "other_failures": sum(selected.values()) - exposed,
        "matched_controls": dict(controls),
        "exceeded_by_track": dict(actual_exceeded),
        "max_explicit_log_error": maximum,
        "solver_admitted": selected["2.6"] >= 7 and selected["2.11"] >= 5,
    }


if __name__ == "__main__":
    print(json.dumps(assess(DOCS / "v214"), allow_nan=False, indent=2))
