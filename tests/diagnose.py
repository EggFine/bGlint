"""Reconstruct the 36 captures, both historical resolutions and every temporal denominator."""

import csv
import json
from pathlib import Path
from math import isclose, sqrt, log1p

docs = Path(__file__).resolve().parents[1] / "docs"
data = json.loads((docs / "v25/ablations.json").read_bytes())
assert len(data) == 36


def rows(file):
    with (docs / file).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


tracks = rows("v22/paths.csv")
assert len({(r["track"], r["anisotropy"], r["samples_per_pixel"]) for r in data}) == 36
for samples in [64, 256]:
    check = rows(f"v22/recheck{samples}/paths.csv")
    assert len(check) == 9
    for old in check:
        runs = [
            r
            for r in data
            if r["material"] == old["material"]
            and r["samples_per_pixel"] == samples
            and all(
                tracks[int(r["track"])][k] == old[k] for k in ("mesh", "af", "light")
            )
        ]
        assert sorted(r["anisotropy"] for r in runs) == [1, 4]
        r = next(r for r in runs if r["anisotropy"] == int(old["af"]))
        for k, v in zip(
            ("auto_log", "test_log", "auto_delta", "test_delta"),
            r["log_rmse"] + r["delta_log_rmse"],
        ):
            assert isclose(float(old[k]), v, rel_tol=1e-8)
for r in data:
    assert r["taa"] is False and r["repeat"] == 2
    for field, weight, total in [
        ("rmse", "pixels", "log_rmse"),
        ("delta_rmse", "overlap", "delta_log_rmse"),
    ]:
        fs = [f for f in r["frames"] if f[weight]]
        denominator = sum(f[weight] for f in fs)
        assert denominator == r["overlap" if weight == "overlap" else "covered"]
        for i in range(2):
            assert isclose(
                r[total][i],
                sqrt(sum(f[field][i] ** 2 * f[weight] for f in fs) / denominator),
            )
    d = r["diagnosis"]
    i = max(
        range(1, 12),
        key=lambda j: r["frames"][j]["delta_rmse"][1] - r["frames"][j]["delta_rmse"][0],
    )
    assert d["pair"] == [i, i + 1] and i + 1 == r["motion"]["worst_pair"]["frame"]
    assert [v["name"] for v in d["variants"]] == [
        "base_direction",
        "no_loss",
        "off_peak_one",
        "confidence_one",
    ]
    assert len(d["footprints"]) == 2
    for p in d["footprints"]:
        assert len(p["dx"]) == len(p["dy"]) == len(p["uv"]) == 2
        assert 0 <= p["isotropic_lod_estimate"] <= 10
        for field in ("reference", "radial"):
            assert abs(log1p(p["cpu_" + field]) - log1p(p["gpu_" + field])) < 1e-5
print("36 matched paths and 72 CPU/WebGL footprint checks passed")
