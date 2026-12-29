"""Recompute the fixed-camera study from full-frame zlib attachments (NumPy)."""

import argparse
import csv
import hashlib
import itertools
import json
import zlib
from pathlib import Path

import numpy as np
from light_report import verify
from sweep_protocol import DOCS, manifest, path_for, variants


def require(ok, where):
    if not ok:
        raise ValueError(str(where))


def close(a, b):
    require(np.allclose(a, b, atol=1e-9, rtol=0), (a, b))


def expanded(t, factor):
    poses = t["frames"]
    result = []
    for a, b in itertools.pairwise(poses):
        for i in range(factor):
            result.append([u + (v - u) * i / factor for u, v in zip(a, b)])
    return result + [poses[-1]]


def read(raw, name, t, factor, peak):
    prefix = raw / (name + "--" + t["name"])
    r = json.loads(prefix.with_suffix(".json").read_bytes())
    frames = r["frames"]
    key = (name, t["name"])
    require(
        r["material"] == name and r["track"] == t["name"] and r["version"] == "2.12.0",
        key,
    )
    require(r["sampling_factor"] == factor and r["peak_source"] == peak, key)
    require(
        (r["mesh"], r["repeat"], r["anisotropy"], r["samples_per_pixel"])
        == (t["mesh"], t["repeat"], t["af"], t["samples"]),
        key,
    )
    require(
        [[f["yaw"], f["pitch"], f["light_degrees"]] for f in frames]
        == expanded(t, factor),
        key,
    )
    require(
        r["resolution"] == [192, 108]
        and r["taa"] is False
        and r["right"] == "radial"
        and r["left"] == peak
        and "SwiftShader" in r["renderer"],
        key,
    )
    verify(r)
    data = zlib.decompress(prefix.with_suffix(".zlib").read_bytes())
    require(hashlib.sha256(data).hexdigest() == r["raw_sha256"], key)
    pixels = np.frombuffer(data, dtype="<f4").reshape(len(frames), 192 * 108, 4)
    mask = pixels[:, :, 3].view("<u4")
    require(np.isin(mask, [0, 1]).all(), key)
    mask = mask.astype(bool)
    valid = pixels[:, :, :3].astype(np.float64)
    require(np.isfinite(valid[mask]).all() and (valid[mask] >= 0).all(), key)
    valid[~mask] = 0
    logs = np.log1p(valid)
    e = logs[:, :, :2] - logs[:, :, 2:]
    both = mask[1:] & mask[:-1]
    diff = np.diff(e, axis=0)
    require(mask.sum() == r["covered"] and both.sum() == r["overlap"], key)

    def rms(x):
        return np.sqrt(np.mean(x * x, axis=0))

    h = rms(e[mask])
    dt = rms(diff[both])
    close(h, r["log_rmse"])
    close(dt, r["delta_log_rmse"])
    pairs = []
    for j, f in enumerate(frames):
        require(mask[j].sum() == f["pixels"], key)
        close(rms(e[j, mask[j]]), f["rmse"])
        if j == 0:
            continue
        subset = diff[j - 1, both[j - 1]]
        require(len(subset) == f["overlap"], key)
        a, b = rms(subset)
        close([a, b], f["delta_rmse"])
        de = subset[:, 0]
        dc = subset[:, 1] - de
        cross = 2 * (de * dc).sum()
        sq = (dc * dc).sum()
        close(
            [cross, sq, cross + sq],
            [f["energy"][k] for k in ("cross", "squared", "difference")],
        )
        pairs.append(
            {
                "material": name,
                "track": t["name"],
                "start": j,
                "end": j + 1,
                "angle_a": frames[j - 1]["light_degrees"],
                "angle_b": f["light_degrees"],
                "overlap": len(subset),
                "single_t": a,
                "radial_t": b,
                "cross": cross,
                "squared": sq,
            }
        )
    end = (
        max(
            range(1, len(frames)),
            key=lambda j: frames[j]["delta_rmse"][1] - frames[j]["delta_rmse"][0],
        )
        + 1
    )
    require(end == r["motion"]["worst_pair"]["frame"], key)
    bad = bool(h[1] > 1.01 * h[0] or dt[1] > 1.01 * dt[0])
    require(r["motion"]["status"] == ("exceeded" if bad else "pass"), key)
    summary = {
        "material": name,
        "track": t["name"],
        "mesh": r["mesh"],
        "af": r["anisotropy"],
        "samples": r["samples_per_pixel"],
        "poses": len(frames),
        "covered": r["covered"],
        "overlap": r["overlap"],
        "worst_end": end,
        "single_h": h[0],
        "radial_h": h[1],
        "single_t": dt[0],
        "radial_t": dt[1],
        "mean_only_h": "",
        "varying_only_h": "",
        "direction": "",
        "exceeded": int(bad),
        "raw_sha256": r["raw_sha256"],
    }
    if r["path"] in ("light", "static"):
        require(
            (mask == mask[0]).all() and r["diagnosis"]["max_filtered_change"] <= 1e-6,
            key,
        )
        ef = e[:, mask[0], :]
        offset = (ef[:, :, 1] - ef[:, :, 0]).mean(axis=0)
        mean = ef[:, :, 0] + offset
        varying = ef[:, :, 1] - offset
        mh = np.sqrt(np.mean(mean**2))
        vh = np.sqrt(np.mean(varying**2))
        close(mh**2 + vh**2, h[0] ** 2 + h[1] ** 2)
        close(np.sqrt(np.mean(np.diff(mean, axis=0) ** 2)), dt[0])
        close(np.sqrt(np.mean(np.diff(varying, axis=0) ** 2)), dt[1])
        summary.update(
            mean_only_h=mh,
            varying_only_h=vh,
            direction=int(mh < h[0] and vh > h[0] and dt[1] > dt[0]),
        )
    return summary, pairs, r


def scores(row):
    return [float(row[k]) for k in ("single_h", "radial_h", "single_t", "radial_t")]


def write(file, rows):
    with file.open("x", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def process(raw, folder):
    summaries = []
    intervals = []
    sources = set()
    directions = []

    def capture(name, t, factor, peak):
        summary, adjacent, r = read(raw, name, t, factor, peak)
        summaries.append(summary)
        intervals.extend(adjacent)
        sources.add((r["studio_sha256"], r["chromium"], r["renderer"]))
        return summary, r

    for row in manifest():
        name = row["material"]
        checks = {}
        for n, tracks in variants(row):
            for t in tracks:
                summary, r = capture(name, t, n, row["peak"])
                checks[t["name"]] = summary
        base = checks[path_for(row)["name"]]
        close(scores(base), scores(row))
        close(scores(base), scores(checks["reverse"]))
        require(scores(checks["static"])[2:] == [0, 0], name)
        by_density = [base["direction"], checks["taps"]["direction"]]
        directions.append(
            {
                "cohort": row["cohort"],
                "material": name,
                "group": row["group"],
                "at64": by_density[0],
                "at256": by_density[1],
                "both": int(all(by_density)),
            }
        )
    old = next(
        x
        for x in json.loads((DOCS / "v25/ablations.json").read_bytes())
        if int(x["track"]) == 1
        and x["samples_per_pixel"] == 64
        and x["anisotropy"] == 1
    )
    old_t = {
        "name": "old1",
        "mesh": old["mesh"],
        "repeat": old["repeat"],
        "af": 1,
        "samples": 64,
        "frames": [
            [f[k] for k in ("yaw", "pitch", "light_degrees")] for f in old["frames"]
        ],
    }
    summary, r = capture("wall_bricks_plaster", old_t, 1, "joint")
    close(scores(summary), [*old["log_rmse"], *old["delta_log_rmse"]])
    require(
        len({arm["delta_log_rmse"] for arm in r["diagnosis"]["gains"]}) == 1
        and summary["exceeded"],
        "old1",
    )
    require(len(sources) == 1, "Mixed software or Studio versions")
    require(
        len(summaries)
        == len(list(raw.glob("*.json")))
        == len(list(raw.glob("*.zlib"))),
        "Unexpected capture",
    )
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "sweeps.csv", summaries)
    write(folder / "intervals.csv", intervals)
    write(folder / "directions.csv", directions)
    print(len(summaries), "runs", len(intervals), "pairs", sources)
    for group in ("primary", "failure", "control"):
        items = [r for r in directions if r["group"] == group]
        print(group, sum(i["both"] for i in items), "/", len(items))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable Python assertions for the historical checks")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    process(a.raw, a.out)
