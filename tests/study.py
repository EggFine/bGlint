"""Regenerate the held-out result and audit every published failure against its frames."""

import json
import math
from pathlib import Path
import sys

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "bench"))
from prospective import failures
from study_report import report, read

root = base / "docs/v22"
computed = report(root)
assert computed == json.loads((root / "results.json").read_bytes())
assert not computed["supplemental"]["passed"]
expected = failures()
assert len(expected) == 9
for samples in (64, 256):
    folder = root / ("recheck" + str(samples))
    rows = read(folder / "paths.csv")
    seen = set()
    for row in rows:
        key = (
            row["material"],
            row["mesh"],
            int(row["af"]),
            None if row["light"] == "reverse" else int(row["light"]),
        )
        assert key in expected and key not in seen
        seen.add(key)
        n, m, a, l = key
        path = folder / "frames" / f"{n}-{m}-af{a}-light{l}"
        d = json.loads(path.with_suffix(".json").read_bytes())
        assert d["samples_per_pixel"] == samples and len(d["frames"]) == 12
        if samples == 64:
            assert row in read(root / "paths.csv")
        assert 1 <= d["heatmap_frame"] <= 12 and 2 <= d["motion_heatmap_frame"] <= 12
        for ext in [".png", "-motion.png"]:
            assert Path(str(path) + ext).read_bytes().startswith(b"\x89PNG")
        for field, metric, weight in (
            ("rmse", "log", "pixels"),
            ("delta_rmse", "delta", "overlap"),
        ):
            for i, side in enumerate(("auto", "test")):
                frames = [r for r in d["frames"] if r[weight]]
                rms = math.sqrt(
                    sum(r[weight] * r[field][i] ** 2 for r in frames)
                    / sum(r[weight] for r in frames)
                )
                assert math.isclose(rms, float(row[side + "_" + metric]), rel_tol=1e-9)
    assert seen == expected
print("120 tracks, 9 failures, 2 reference densities and 36 heatmaps verified")
