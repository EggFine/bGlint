"""Independent checks on full resolution, unrounded WebGL floats and per-frame sums."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import json
from math import isclose, log1p, sqrt
from pathlib import Path
import struct
import zlib

PRIMARY = ("forest_ground_05", "mixed_brick_wall")
COLUMNS = "material track frames af samples covered overlap single_h radial_h single_t radial_t cross squared difference half_h unit_h increased_h half_t unit_t increased_t max_filtered_change status".split()


def close(a, b):
    if not isclose(a, b, abs_tol=2e-11, rel_tol=2e-9):
        raise ValueError(f"Mismatch {a} vs {b}")


def pixel_check(data, report):
    """CPU replay uses no JS code and computes correction directly from two radiances."""
    assert sha256(data).hexdigest() == report["raw_sha256"]
    size = 192 * 108 * 16
    assert len(data) == size * len(report["frames"])
    prior = {}
    for index, f in enumerate(report["frames"]):
        current = {}
        cross = power = 0
        coverage = 0
        h = [0, 0]
        t = [0, 0]
        for k, (b, r, target, valid) in enumerate(
            struct.iter_unpack("<fffI", data[index * size : (index + 1) * size])
        ):
            if valid != 1:
                continue
            e = log1p(b) - log1p(target)
            c = log1p(r) - log1p(b)
            current[k] = (e, c)
            h[0] += e**2
            h[1] += (e + c) ** 2
            if k in prior:
                coverage += 1
                de = e - prior[k][0]
                dc = c - prior[k][1]
                t[0] += de**2
                t[1] += (de + dc) ** 2
                cross += 2 * de * dc
                power += dc**2
        assert (len(current), coverage) == (f["pixels"], f["overlap"])
        for j in (0, 1):
            close(sqrt(h[j] / len(current)), f["rmse"][j])
            if coverage:
                close(sqrt(t[j] / coverage), f["delta_rmse"][j])
        if coverage:
            close(cross, f["energy"]["cross"])
            close(power, f["energy"]["squared"])
        prior = current


def verify(r):
    frames = r["frames"]
    assert len(frames) == 11 * r["sampling_factor"] + 1
    assert r["resolution"] == [192, 108] and not r["taa"] and r["right"] == "radial"
    assert r["left"] == r["peak_source"] and "SwiftShader" in r["renderer"]
    assert frames[0]["delta_rmse"] is None and not frames[0]["overlap"]
    for key, field, den, total in [
        ("rmse", "pixels", "covered", "log_rmse"),
        ("delta_rmse", "overlap", "overlap", "delta_log_rmse"),
    ]:
        used = [f for f in frames if f[field]]
        assert r[den] == sum(f[field] for f in used)
        for j in [0, 1]:
            close(
                sqrt(sum(f[field] * f[key][j] ** 2 for f in used) / r[den]), r[total][j]
            )
    d = r["diagnosis"]
    for f in frames[1:]:
        a, b = f["delta_rmse"]
        e = f["energy"]
        close(e["cross"] + e["squared"], e["difference"])
        close(e["difference"], f["overlap"] * (b * b - a * a))
    for k in ("cross", "squared", "difference"):
        close(sum(f["energy"][k] for f in frames[1:]), d["energy"][k])
    a, b = r["delta_log_rmse"]
    close(d["energy"]["difference"], (b * b - a * a) * r["overlap"])
    gains = d["gains"]
    assert [x["name"] for x in gains] == ["half", "unit", "increased"]
    for k in ("log_rmse", "delta_log_rmse"):
        assert abs(r[k][1] - gains[1][k]) <= 1e-6
    if r["path"] in ("light", "static"):
        assert d["max_filtered_change"] <= 1e-6
        p, q = d["footprints"]
        for k in ("base_roughness", "normal_length", "loss"):
            close(p[k], q[k])
    if r["path"] == "static":
        assert a == b == 0 and r["motion"]["temporal"]["relative"] is None
    return [
        r["material"],
        r["track"],
        len(frames),
        r["anisotropy"],
        r["samples_per_pixel"],
        r["covered"],
        r["overlap"],
        *r["log_rmse"],
        a,
        b,
        *[d["energy"][k] for k in ("cross", "squared", "difference")],
        *[v[k] for k in ("log_rmse", "delta_log_rmse") for v in gains],
        d["max_filtered_change"],
        r["motion"]["status"],
    ]


def eligible(rows):
    cases = [
        r
        for r in rows
        if r["material"] in PRIMARY and r["track"] in ("light-flat", "taps")
    ]
    return (
        {(r["material"], int(r["samples"])) for r in cases}
        == {(n, t) for n in PRIMARY for t in (64, 256)}
        and len(cases) == 4
        and all(
            float(r["half_t"]) < float(r["radial_t"]) < float(r["increased_t"])
            for r in cases
        )
    )


def pairs(src, out):
    """Expose every adjacent pair, plus both same-pixel samples at the worst pair."""
    columns = "material track start end from_deg to_deg overlap single_t radial_t cross squared difference x y".split()
    features = "gpu_reference gpu_radial base_roughness normal_length off_peak confidence".split()
    columns += [k + suffix for suffix in ("_a", "_b") for k in features]
    total = 0
    with out.open("x", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(columns)
        for path in sorted(src.glob("*.json")):
            r = json.loads(path.read_bytes())
            verify(r)
            d = r["diagnosis"]
            for i, (a, b) in enumerate(zip(r["frames"], r["frames"][1:]), start=1):
                row = [
                    r["material"],
                    r["track"],
                    i,
                    i + 1,
                    a["light_degrees"],
                    b["light_degrees"],
                    b["overlap"],
                    *b["delta_rmse"],
                ]
                row += [b["energy"][k] for k in ("cross", "squared", "difference")]
                if d["pair"] == [i, i + 1]:
                    row += d["pixel_bottom_left"]
                    row += [point[k] for point in d["footprints"] for k in features]
                w.writerow(row + [""] * (len(columns) - len(row)))
                total += 1
    print(total, "unique adjacent pairs")


def run(src, out, primary):
    records = defaultdict(dict)
    written = []
    builds = set()
    for p in sorted(src.glob("*.json")):
        r = json.loads(p.read_bytes())
        if primary and (
            r["material"] not in PRIMARY or r["track"] not in ("light-flat", "taps")
        ):
            continue
        assert r["track"] not in records[r["material"]]
        records[r["material"]][r["track"]] = r
        builds.add((r["studio_sha256"], r["chromium"], r["renderer"]))
        if r["material"] in PRIMARY and r["track"] in ("light-flat", "taps"):
            pixel_check(zlib.decompress(p.with_suffix(".zlib").read_bytes()), r)
        written.append(dict(zip(COLUMNS, verify(r), strict=True)))
    assert len(builds) == 1 and len(written) == (4 if primary else 72)
    if not primary:
        for name in (*PRIMARY, "coral_ground_02"):
            series = records[name]
            for k in ("log_rmse", "delta_log_rmse"):
                for a, b in zip(series["light-flat"][k], series["reverse"][k]):
                    close(a, b)
            for m in (2, 4):
                for a, b in zip(
                    series["light-flat"]["frames"],
                    series["dense" + str(m)]["frames"][::m],
                    strict=True,
                ):
                    assert (
                        a["rmse"] == b["rmse"]
                        and a["light_degrees"] == b["light_degrees"]
                    )
    with out.open("x", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(written)
    print(
        len(written),
        "captures, four full CPU replays. Predicted directions:",
        eligible(written),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("csv", type=Path)
    p.add_argument("--primary", action="store_true")
    p.add_argument(
        "--pairs", type=Path, help="Also export the full set of adjacent pairs"
    )
    a = p.parse_args()
    if a.primary and a.pairs:
        p.error("--pairs needs all control cases")
    run(a.source, a.csv, a.primary)
    if a.pairs:
        pairs(a.source, a.pairs)
