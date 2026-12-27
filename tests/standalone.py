"""Verify standalone shader semantics, including the two-layer mixing rule."""
import csv
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from standalone import shade, TRACKS, METHODS
from compare import aggregate, load


def test_angles():
    packed = np.array([[[.5, .5, 1., .5]]])
    single = shade(packed, (0, 0, 0))
    np.testing.assert_allclose(single, 4/np.pi, atol=1e-12)
    pair = np.array([[[.5, .5, .5, .2, .5, .5, 1., .8]]])
    np.testing.assert_allclose(shade(pair, (0, 0, 0)), .2*single+.8*.25/np.pi)
    for view in TRACKS.values():
        np.testing.assert_allclose(shade(pair, view), shade(np.roll(pair, 4, axis=2), view))
    assert shade(packed, (0, 120, 0))[0][0] == 0


def verify():
    names = {}
    for suite, manifest in (("initial", "polyhaven"), ("holdout", "holdout")):
        lines = (ROOT / "bench" / (manifest + ".txt")).read_text().splitlines()
        names[suite] = {l.split()[0].removesuffix("_Rough.png")
                        for l in lines if l.split()[0].endswith("_Rough.png")}
    assert len(names["initial"]) == 10 and len(names["holdout"]) == 6
    assert names["initial"].isdisjoint(names["holdout"])
    for filename in ("standalone", "bakes"):
        with (ROOT / "docs" / (filename + ".csv")).open() as stream:
            rows = list(csv.DictReader(stream))
        tracks = TRACKS if filename == "standalone" else [None]
        expected = {(s, n, t, m) for s, ns in names.items() for n in ns for t in tracks for m in METHODS}
        for r in rows:
            expected.remove((r["suite"], r["material"], r.get("track"), r["method"]))
            if filename == "standalone":
                assert all(0 <= float(r[k]) < float("inf") for k in ("log_rmse", "delta_log_rmse"))
            else:
                assert int(r["bytes"]) == (11185296 if r["method"] == "dual" else 5592872)
                assert 0 <= int(r["split_texels"]) <= int(r["filtered_texels"])
        assert not expected


def summary():
    rows = load(ROOT / "docs")
    for i, (gain, wins) in enumerate([(10.94, 31), (4.92, 32)]):
        _, _, _, improvement, good, bad, gains = aggregate(rows, i)
        assert round(improvement, 2) == gain and good == wins and bad == 48-wins
        assert len(gains) == 48
    # The ratio of means differs from the arithmetic mean of per-track ratios.
    toy = {1: {"box": (5,), "fit": (5,), "dual": (2,)},
           2: {"box": (1,), "fit": (1,), "dual": (1,)}}
    assert aggregate(toy, 0)[3:6] == (50., 1, 0)


test_angles()
verify()
summary()
