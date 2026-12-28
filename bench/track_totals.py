"""Keep per-frame inputs for independently reconstructing the 120 path error totals."""

import csv
import json
from pathlib import Path
import math
import sys

ROOT = Path(__file__).resolve().parents[1] / "docs"


def rows(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write(source, output):
    with output.open("x", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            "track frame yaw pitch degrees pixels overlap auto_log test_log auto_delta test_delta".split()
        )
        for i, r in enumerate(rows(ROOT / "v22/paths.csv")):
            degree = r["light"] if r["light"] != "reverse" else "None"
            path = (
                source / f"{r['material']}-{r['mesh']}-af{r['af']}-light{degree}.json"
            )
            d = json.loads(path.read_bytes())
            if d["material"] != r["material"] or d["samples_per_pixel"] != 64:
                raise ValueError(path)
            for j, t in enumerate(d["frames"]):
                w.writerow(
                    [
                        i,
                        j + 1,
                        t["yaw"],
                        t["pitch"],
                        t["light_degrees"],
                        t["pixels"],
                        t["overlap"],
                        *t["rmse"],
                        *(t["delta_rmse"] or ("", "")),
                    ]
                )


def check():
    data = rows(ROOT / "v25/frames.csv")
    tracks = rows(ROOT / "v22/paths.csv")
    assert len(data) == 1440 and len(tracks) == 120
    for i, r in enumerate(tracks):
        group = data[12 * i : 12 * (i + 1)]
        for j, g in enumerate(group):
            assert (int(g["track"]), int(g["frame"])) == (i, j + 1)
            assert 0 <= int(g["overlap"]) <= int(g["pixels"]) <= 192 * 108
            assert (int(g["overlap"]) == 0) == (j == 0)
            angle = -148 + 180 * j / 11 if r["light"] == "reverse" else int(r["light"])
            assert math.isclose(float(g["degrees"]), angle, abs_tol=1e-9)
        for k in ("auto_log", "test_log", "auto_delta", "test_delta"):
            field = "overlap" if k.endswith("delta") else "pixels"
            total = sum(int(x[field]) for x in group)
            score = math.sqrt(
                sum(int(x[field]) * float(x[k] or 0) ** 2 for x in group) / total
            )
            assert math.isclose(score, float(r[k]), rel_tol=1e-10)
    sweep = rows(ROOT / "v25/sweeps.csv")
    pairs = {(r["material"], r["af"], r["sweep"]): r for r in sweep}
    assert len(sweep) == len(pairs) == 48
    for row in tracks:
        if row["light"] != "reverse":
            continue
        for af in ("1", "4"):
            f, r = [
                pairs[row["material"], af, direction]
                for direction in ("forward", "reverse")
            ]
            for old, new in zip(
                ("auto_log", "test_log", "auto_delta", "test_delta"),
                ("single_log", "radial_log", "single_delta", "radial_delta"),
            ):
                assert math.isclose(float(f[new]), float(r[new]), abs_tol=1e-10)
                if af == "4":
                    assert math.isclose(float(row[old]), float(r[new]), abs_tol=1e-10)
    print("1440 frames, 120 trajectory totals and 24 forward/reverse pairs verified")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        write(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        check()
