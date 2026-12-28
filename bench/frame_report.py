"""Recompute weighted highlight and motion errors from the archived camera frames."""
from pathlib import Path
from math import isclose, sqrt
import csv
import json
import struct
import sys

from radial import risk_tracks


def verify(root, method):
    summaries = {}
    with (root / (method+".csv")).open(encoding="utf-8") as file:
        for r in csv.DictReader(file):
            key = r["material"], r["mesh"], int(r["af"]), int(r["light"]), int(r["samples"])
            summaries[key] = r
    missing = risk_tracks() if method != "held" else {("exterior_wall_cladding_03", "plane", 4, 32, 64)}
    count = len(missing)
    for src in sorted((root/method).glob("*.json")):
        t = json.loads(src.read_text(encoding="utf-8"))
        key = t["material"], t["mesh"], t["anisotropy"], t["light_degrees"], t["samples_per_pixel"]
        missing.remove(key)
        row = summaries[key]
        frames = t["frames"]
        assert t["path"] == "camera" and len(frames) == 12 and t["left"] == row["peak"]
        assert t["right"] == ("directional" if method == "directional" else "radial")
        assert frames[0]["overlap"] == 0 and frames[0]["delta_rmse"] is None
        for i, side in enumerate(("auto", "test")):
            for field, weight, result, suffix in (("rmse", "pixels", "log_rmse", "log"),
                                                   ("delta_rmse", "overlap", "delta_log_rmse", "delta")):
                total = sum(f[weight] for f in frames)
                assert total == t["covered" if field == "rmse" else "overlap"]
                metric = sqrt(sum(f[field][i]**2 * f[weight] for f in frames if f[weight])/total)
                assert isclose(metric, t[result][i], abs_tol=1e-10)
                assert isclose(metric, float(row[side+"_"+suffix]), abs_tol=1e-9), src
        worst = max(range(len(frames)), key=lambda i: frames[i]["rmse"][1]-frames[i]["rmse"][0])+1
        assert worst == t["heatmap_frame"] == t["risk"]["largest_increase_frame"]
        raw = src.with_suffix(".png").read_bytes()
        assert raw[:8] == b"\x89PNG\r\n\x1a\n" and list(struct.unpack(">II", raw[16:24])) == t["resolution"]
    assert not missing, missing
    print(method, count, "tracks checked against frame totals and saved heatmaps")


if __name__ == "__main__":
    for case in ("directional", "radial", "held"):
        verify(Path(sys.argv[1]), case)
