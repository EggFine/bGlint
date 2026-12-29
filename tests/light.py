"""Recheck public control rows without a renderer. Optional raw runs are verified by light_report.py."""

import csv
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


if __name__ == "__main__":
    control()
    assert len(check("primary.csv")) == 4
    print("Verified the intervention directions and fixed length/direction controls")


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


if __name__ == "__main__":
    filtering()
