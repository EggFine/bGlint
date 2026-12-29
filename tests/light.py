"""Recheck public control rows without a renderer. Optional raw runs are verified by light_report.py."""

import csv
import json
from pathlib import Path
import sys
from math import isclose

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "bench"))
from light_report import eligible
from filter_terms import terms


class Fixture:
    def __init__(self, flip=False, radial=False, direction=False):
        self.flip = flip
        self.radial = radial
        self.direction = direction
        self.w = self.h = 4

    def read(self, level, x, y):
        shrink = 12 if self.radial else 0
        sign = -1 if self.flip and x % 2 else 1
        return (
            (255 - shrink) if sign == 1 else shrink,
            128,
            104 if self.direction else 128,
            128,
        )


def control():
    t = terms(Fixture(), Fixture(radial=True), Fixture(direction=True), 0.5, 0.5, 1)
    assert isclose(t[1], 24 / 255) and abs(t[3]) < 1e-12 and abs(t[6]) < 1e-12
    t = terms(
        Fixture(True), Fixture(True, True), Fixture(True, direction=True), 0.5, 0.5, 1
    )
    assert t[3] > 0.75 and t[6] > 0.9 and isclose(t[4], sum(t[1:4]), abs_tol=1e-13)


def check(name):
    with (root / "docs" / "v210" / name).open() as f:
        rows = list(csv.DictReader(f))
    assert eligible(rows)
    for r in rows:
        s, q, c, e, d = (
            float(r[k])
            for k in ["single_t", "radial_t", "cross", "squared", "difference"]
        )
        assert isclose(c + e, d, rel_tol=2e-8, abs_tol=2e-11)
        assert isclose(
            (q * q - s * s) * int(r["overlap"]), d, rel_tol=2e-8, abs_tol=2e-11
        )
        assert abs(q - float(r["unit_t"])) <= 1e-6
        if r["track"] == "static":
            assert s == q == 0
    return rows


def filtering():
    with (root / "docs/v210/filter.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 390 and len({r["material"] for r in rows}) == 3
    for r in rows:
        a, q, c, d, flat, unit = [
            float(r[k])
            for k in (
                "encoding",
                "quantization",
                "cancellation",
                "total",
                "aligned",
                "equal_lengths",
            )
        ]
        assert (
            min(c, unit) > -1e-13
            and abs(a + q + c - d) < 1e-13
            and abs(flat - a - q) < 1e-13
        )


def pairs(full):
    with (root / "docs/v210/frame_pairs.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 924
    for key, record in full.items():
        group = [r for r in rows if (r["material"], r["track"]) == key]
        assert len(group) == int(record["frames"]) - 1
        assert sum(int(r["overlap"]) for r in group) == int(record["overlap"])
        for i, r in enumerate(group):
            assert int(r["start"]) == i + 1 and int(r["end"]) == i + 2
            if i:
                assert r["from_deg"] == group[i - 1]["to_deg"]
            c, q, d = map(float, (r["cross"], r["squared"], r["difference"]))
            assert abs(c + q - d) < 2e-10
            assert (
                abs(
                    (float(r["radial_t"]) ** 2 - float(r["single_t"]) ** 2)
                    * int(r["overlap"])
                    - d
                )
                < 2e-10
            )
        for field in ("cross", "squared", "difference"):
            assert isclose(
                sum(float(r[field]) for r in group), float(record[field]), abs_tol=2e-10
            )
        (worst,) = [r for r in group if r["x"]]
        assert 0 <= int(worst["x"]) < 192 and 0 <= int(worst["y"]) < 108
        for side in ("a", "b"):
            assert (
                float(worst["gpu_reference_" + side]) >= 0
                and float(worst["gpu_radial_" + side]) >= 0
            )
            for field in ("base_roughness", "off_peak", "confidence"):
                assert 0 <= float(worst[field + "_" + side]) <= 1
        if record["track"] in (
            "light-flat",
            "taps",
            "isotropic",
            "sphere",
            "dense2",
            "dense4",
            "static",
            "reverse",
        ):
            for field in ("normal_length", "base_roughness"):
                assert worst[field + "_a"] == worst[field + "_b"]


def series():
    rows = check("measurements.csv")
    full = {(r["material"], r["track"]): r for r in rows}
    assert len(full) == len(rows) == 72
    pairs(full)
    for r in check("primary.csv"):
        assert full[r["material"], r["track"]] == r
    historical = json.loads((root / "docs/v25/ablations.json").read_bytes())
    old = [r for r in rows if r["track"].startswith("old")]
    assert len(old) == 9
    for r in old:
        (prior,) = [
            q
            for q in historical
            if q["material"] == r["material"]
            and "old" + str(q["track"]) == r["track"]
            and q["samples_per_pixel"] == 64
            and q["anisotropy"] == int(r["af"])
        ]
        assert r["status"] == "exceeded"
        for suffix, key in [("h", "log_rmse"), ("t", "delta_log_rmse")]:
            assert [float(r[k + "_" + suffix]) for k in ("single", "radial")] == prior[
                key
            ]
    for kind, count in (
        ("light-flat", 9),
        ("isotropic", 6),
        ("taps", 9),
        ("sphere", 0),
    ):
        group = [r for r in rows if r["track"] == kind]
        assert (
            len(group) == 12 and sum(r["status"] == "exceeded" for r in group) == count
        )
        assert all(float(r["max_filtered_change"]) <= 1e-6 for r in group)
    for material in ("forest_ground_05", "mixed_brick_wall", "coral_ground_02"):
        reference = full[material, "light-flat"]
        for k in ("single_h", "radial_h", "single_t", "radial_t"):
            assert isclose(
                float(reference[k]), float(full[material, "reverse"][k]), abs_tol=2e-11
            )
        for factor in (2, 4):
            d = full[material, "dense" + str(factor)]
            assert int(d["frames"]) == 11 * factor + 1
            assert int(reference["overlap"]) * factor == int(d["overlap"])
            assert (
                int(reference["covered"]) * int(d["frames"]) == int(d["covered"]) * 12
            )
        assert full[material, "static"]["radial_t"] in ("0.0", "0")
        assert full[material, "camera"]["status"] == "pass"


if __name__ == "__main__":
    control()
    filtering()
    series()
    print(
        "Verified 72 light controls, including 9 historical replays, and 390 explicit footprints"
    )
