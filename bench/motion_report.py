"""Check the lock and aggregate 24 complete blocks, resampling only whole materials."""

import argparse
import csv
import json
import math
from pathlib import Path
import random
import statistics

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/v26"
NAMES = [
    line.split()[0][:-11]
    for line in (ROOT / "bench/validation26.txt").read_text().splitlines()
    if line.split()[0].endswith("_nor_gl.png")
]
STAGES = {"check": ROOT / "examples/motion.json", "eval": FOLDER / "paths.json"}
METHODS = ["single", "guarded", "checked", "radial"]
KEYS = ["single_log", "radial_log", "single_delta", "radial_delta"]


def protocol():
    assert len(set(NAMES)) == len(NAMES) == 24
    poses = set()
    for stage, file in STAGES.items():
        group = json.loads(file.read_bytes())["tracks"]
        assert len(group) == (3 if stage == "check" else 12)
        for t in group:
            frames = t["frames"]
            assert len(frames) == 12 and t["samples"] == 64
            key = tuple(map(tuple, frames))
            assert key not in poses and key[::-1] not in poses
            poses.add(key)
            c = len(set((a, b) for a, b, l in frames)) > 1
            l = len(set(f[2] for f in frames)) > 1
            assert c or l
            kind = ("joint" if c else "light") if l else "camera"
            assert kind in t["name"]
            yield stage, t, kind


def extract(raw, output):
    with output.open("x", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "material",
                "guarded",
                "stage",
                "track",
                "motion",
                "mesh",
                "af",
                "repeat",
                "covered",
                "overlap",
                "peak",
                *KEYS,
                "status",
                "worst_frame",
                "worst_pair_end",
                "highlight_difference",
                "temporal_difference",
            ]
        )
        for name in NAMES:
            runs = {
                s: json.loads((raw / f"{name}-{s}.json").read_bytes()) for s in STAGES
            }
            for s, t, kind in protocol():
                result = runs[s]
                assert name == result["material"]
                (r,) = [r for r in result["paths"] if r["track"] == t["name"]]
                assert (
                    r["path"] == kind
                    and r["samples_per_pixel"] == 64
                    and r["texture_size"] == [1024, 1024]
                )
                assert (
                    r["resolution"] == [192, 108]
                    and "SwiftShader" in r["renderer"]
                    and not r["taa"]
                )
                assert [
                    [v["yaw"], v["pitch"], v["light_degrees"]] for v in r["frames"]
                ] == t["frames"]
                for key, weight, denom, total in (
                    ("rmse", "pixels", "covered", "log_rmse"),
                    ("delta_rmse", "overlap", "overlap", "delta_log_rmse"),
                ):
                    frames = [v for v in r["frames"] if v[weight]]
                    assert sum(v[weight] for v in frames) == r[denom]
                    for i in (0, 1):
                        assert math.isclose(
                            math.sqrt(
                                sum(v[key][i] ** 2 * v[weight] for v in frames)
                                / r[denom]
                            ),
                            r[total][i],
                        )
                w.writerow(
                    [
                        name,
                        int(result["guarded"]),
                        s,
                        r["track"],
                        r["path"],
                        r["mesh"],
                        r["anisotropy"],
                        r["repeat"],
                        r["covered"],
                        r["overlap"],
                        r["left"],
                        *r["log_rmse"],
                        *r["delta_log_rmse"],
                        r["motion"]["status"],
                        r["motion"]["worst_frame"]["frame"],
                        r["motion"]["worst_pair"]["frame"],
                        r["motion"]["highlight"]["difference"],
                        r["motion"]["temporal"]["difference"],
                    ]
                )


def read(source=FOLDER / "measures.csv"):
    with source.open() as f:
        records = list(csv.DictReader(f))
    paths = list(protocol())
    assert len(records) == len(paths) * len(NAMES)
    decisions = {}
    for i, name in enumerate(NAMES):
        group = records[i * 15 : i * 15 + 15]
        assert len({(r["guarded"], r["peak"]) for r in group}) == 1
        assert group[0]["guarded"] in ("0", "1")
        for r, (stage, t, kind) in zip(group, paths, strict=True):
            assert (
                r["material"],
                r["stage"],
                r["track"],
                r["motion"],
                r["mesh"],
                int(r["af"]),
                int(r["repeat"]),
            ) == (name, stage, t["name"], kind, t["mesh"], t["af"], t["repeat"])
            assert 0 < int(r["overlap"]) < int(r["covered"]) <= 12 * 192 * 108
            for key in KEYS:
                r[key] = float(r[key])
                assert math.isfinite(r[key]) and r[key] > 0
            fail = any(
                r["radial_" + k] > 1.01 * r["single_" + k] for k in ("log", "delta")
            )
            assert (
                1 <= int(r["worst_frame"]) <= 12 and 2 <= int(r["worst_pair_end"]) <= 12
            )
            assert math.isclose(
                float(r["highlight_difference"]), r["radial_log"] - r["single_log"]
            )
            assert math.isclose(
                float(r["temporal_difference"]), r["radial_delta"] - r["single_delta"]
            )
            assert r["status"] == ("exceeded" if fail else "pass")
        guarded = group[0]["guarded"] == "1"
        veto = [
            r["track"] for r in group if r["stage"] == "check" and r["status"] != "pass"
        ]
        decisions[name] = dict(
            single=False,
            guarded=guarded,
            checked=guarded and not veto,
            radial=True,
            veto=veto,
        )
    return [r for r in records if r["stage"] == "eval"], decisions


def aggregate(source=FOLDER / "measures.csv"):
    import numpy as np

    records, decisions = read(source)
    rng = random.Random(202628)
    draws = np.asarray([rng.choices(range(24), k=24) for _ in range(10000)])
    results = {"materials": decisions, "by_motion": {}}
    for kind in ("all", "camera", "light", "joint"):
        group = [r for r in records if kind == "all" or r["motion"] == kind]
        assert len(group) == (288 if kind == "all" else 96)
        out = results["by_motion"][kind] = {}

        def values(m, k, group=group):
            return np.array(
                [
                    r[("radial_" if decisions[r["material"]][m] else "single_") + k]
                    for r in group
                ]
            )

        for method in METHODS:
            d = out[method] = {
                "radial_count": sum(v[method] for v in decisions.values())
            }
            failures = set()
            for key in ("log", "delta"):
                a = values(method, key)
                delta = 100 * (a / values("single", key) - 1)
                failures.update(np.flatnonzero(delta > 1).tolist())
                row = group[int(delta.argmax())]
                s = d[key] = {
                    "mean_rmse": float(statistics.mean(a)),
                    "over_limit": int((delta > 1).sum()),
                    "max_loss_pct": max(0, float(delta.max())),
                    "worst": row["material"] + "/" + row["track"],
                }

                def resample(scores):
                    return scores.reshape(24, -1).sum(axis=1)[draws].sum(axis=1)

                for baseline in ("single", "guarded"):
                    b = values(baseline, key)
                    gains = 100 * (1 - resample(a) / resample(b))
                    s["gain_vs_" + baseline] = {
                        "pct": float(100 * (1 - a.sum() / b.sum())),
                        "ci95": np.percentile(gains, [2.5, 97.5]).tolist(),
                    }
            d["failed_paths"] = len(failures)
            d["failed_materials"] = len({group[i]["material"] for i in failures})
    d = results["by_motion"]["all"]["checked"]
    results["superiority"] = bool(
        d["radial_count"]
        and not d["failed_paths"]
        and d["log"]["gain_vs_guarded"]["pct"] >= 1
        and d["delta"]["gain_vs_guarded"]["pct"] >= 0
    )
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--extract", type=Path)
    p.add_argument("--out", type=Path, default=FOLDER / "measures.csv")
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    if args.extract:
        extract(args.extract, args.out)
    if args.write:
        (FOLDER / "results.json").write_text(
            json.dumps(aggregate(args.out), indent=2) + "\n"
        )
    else:
        records, decisions = read(args.out)
        assert len(records) == 288
    print("24 materials, 72 project checks and 288 evaluation paths")
