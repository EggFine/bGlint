"""Replay the locked 2.11 decision offline, from raw frames or the published table."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from math import fsum, isfinite
from pathlib import Path
from random import Random
from statistics import median

from holdout import ROOT, read, validate_screen, verify
from paths211 import tracks

ARMS = ("single", "guarded", "bounded", "project")
FIELDS = ("h", "t")
SEED = 2026112
DRAWS = 10000


def cohort():
    files = {
        line.split()[0]: line.split()[1]
        for line in (ROOT / "bench/validation211.txt").read_text().splitlines()
    }
    names = [k[:-11] for k in files if k.endswith("_nor_gl.png")]
    assert len(names) == 24 and len(set(files.values())) == 48
    return {
        name: {
            k: files[name + suffix]
            for k, suffix in (("normal", "_nor_gl.png"), ("roughness", "_Rough.png"))
        }
        for name in names
    }


def schedule():
    group = verify.protocol(read(ROOT / "docs/v211/paths.json"))
    assert tracks() == group and Counter(
        t["name"].split("-")[0] for t in group
    ) == dict(light=4, joint=4, camera=4)
    seen = set()
    for t in group:
        frames = tuple(tuple(f) for f in t["frames"])
        assert (
            len(set(frames)) == 12 and frames not in seen and frames[::-1] not in seen
        )
        seen.add(frames)
    return group


def comparison(a, b):
    """Require the simultaneous conventional arm to match down to the frame."""
    for k in (
        "version",
        "renderer",
        "lighting",
        "peak_source",
        "compression",
        "distance",
        "covered",
        "overlap",
        "path",
        "track",
    ):
        assert a[k] == b[k], k
    for x, y in zip(a["frames"], b["frames"], strict=True):
        for k in ("pixels", "overlap"):
            assert x[k] == y[k]
        for k in ("rmse", "delta_rmse"):
            if x[k] is not None:
                assert x[k][0] == y[k][0]


def observations(work):
    project = validate_screen(work)
    pairs = read(work / "payloads-paired/pairs.json")["records"]
    inputs = cohort()
    assert list(pairs) == list(inputs)
    group = schedule()
    for job in project["jobs"]:
        name = job["name"]
        pair = pairs[name]
        assert inputs[name] == {k: v["sha256"] for k, v in pair["inputs"].items()}
        selected = pair["guarded"]

        def paths(arm):
            d = read(work / "heldout" / f"{name}--{arm}.json")
            assert (
                d["material"] == name
                and d["arm"] == arm
                and d["backend"] == project["backend"]
            )
            assert (
                d["manual_single"] == job["manual_single"]
                and d["single"] == pair["single"]
            )
            assert d["radial"] == (
                pair["radial"] if arm == "original" else pair["candidate"]["sha256"]
            )
            return d["paths"]

        original = paths("original")
        bounded = paths("bounded") if selected else original
        for track, a, b in zip(group, original, bounded, strict=True):
            kind = track["name"].split("-")[0]
            for r in (a, b):
                verify.score(r, track)
                assert r["texture_size"] == [1024, 1024] and r["sampling_factor"] == 1
                assert (
                    r["renderer"] == job["binding"]["device"]["renderer"]
                    and "SwiftShader" in r["renderer"]
                )
                assert (
                    r["path"] == kind
                    and r["left"] == r["peak_source"] == pair["peak"]
                    and r["right"] == "radial"
                )
            comparison(a, b)
            row = dict(
                material=name,
                track=track["name"],
                motion=kind,
                radial=int(selected),
                override=int(job["manual_single"]),
                screen=job["status"],
                covered=a["covered"],
                overlap=a["overlap"],
            )
            for metric, k in zip(FIELDS, ("log_rmse", "delta_log_rmse")):
                u, v = a[k]
                row.update(
                    {
                        f"single_{metric}": u,
                        f"guarded_{metric}": v if selected else u,
                        f"bounded_{metric}": b[k][1] if selected else u,
                        f"project_{metric}": v if job["layout"] == verify.RADIAL else u,
                    }
                )
            yield row


def check(data):
    group = schedule()
    names = cohort()
    expected = [(name, t["name"]) for name in names for t in group]
    assert [(r["material"], r["track"]) for r in data] == expected
    routing = {}
    for r in data:
        assert (
            r["motion"] == r["track"].split("-")[0]
            and min(int(r[k]) for k in ("covered", "overlap")) > 0
        )
        state = (int(r["radial"]), int(r["override"]), r["screen"])
        assert state == routing.setdefault(r["material"], state)
        radial, override, screen = state
        assert radial in (0, 1) and screen in ("pass", "exceeded", "inconclusive")
        assert override == int(radial and screen != "pass")
        for metric in FIELDS:
            u, v, b, p = [float(r[f"{arm}_{metric}"]) for arm in ARMS]
            assert all(isfinite(x) and x >= 0 for x in [u, v, b, p]) and u > 0
            assert radial or u == v == b
            assert p == (u if override else v)
    return routing


def interval(values):
    """Linear interpolation at 2.5% and 97.5% of the ordered paired draws."""
    s = sorted(values)

    def percentile(q):
        index = (len(s) - 1) * q
        i = int(index)
        return s[i] + (s[i + 1] - s[i]) * (index - i)

    return [percentile(0.025), percentile(0.975)]


def bootstrap(rows):
    # The unit of resampling is one material, including all 12 paths and every arm.
    blocks = defaultdict(list)
    for r in rows:
        blocks[r["material"]].append(r)
    assert len(blocks) == 24 and all(len(g) == 12 for g in blocks.values())
    keys = [f"{arm}_{k}" for arm in ARMS for k in FIELDS]
    sums = {
        k: [fsum(float(r[k]) for r in group) for group in blocks.values()] for k in keys
    }
    scores = defaultdict(list)
    rng = Random(SEED)
    for _ in range(DRAWS):
        draw = rng.choices(range(24), k=24)
        total = {k: fsum(values[i] for i in draw) for k, values in sums.items()}
        for target, ref in (
            ("bounded", "guarded"),
            ("bounded", "single"),
            ("guarded", "single"),
            ("project", "single"),
            ("project", "guarded"),
        ):
            for k in FIELDS:
                scores[f"{target}_vs_{ref}_{k}"].append(
                    100 * (1 - total[f"{target}_{k}"] / total[f"{ref}_{k}"])
                )
    return {k: interval(v) for k, v in scores.items()}


def aggregate(rows):
    result = {}
    for method in ARMS:
        record = {}
        failed = set()
        for k in FIELDS:

            def value(r, m=method):
                return float(r[f"{m}_{k}"])

            def ratio(r):
                return value(r) / value(r, "single")

            worst = max(rows, key=ratio)
            bad = [r for r in rows if value(r) > value(r, "single") * 1.01]
            failed.update((r["material"], r["track"]) for r in bad)
            score = fsum(value(r) for r in rows)
            record[k] = dict(
                mean_rmse=score / len(rows),
                gain_vs_guarded=100
                * (1 - score / fsum(value(r, "guarded") for r in rows)),
                gain_vs_single=100
                * (1 - score / fsum(value(r, "single") for r in rows)),
                worst=dict(
                    material=worst["material"],
                    track=worst["track"],
                    increase=100 * (ratio(worst) - 1),
                    single=value(worst, "single"),
                    actual=value(worst),
                ),
                over=len(bad),
            )
        result[method] = dict(
            **record,
            exceeded=len(failed),
            affected_materials=len({n for n, _ in failed}),
        )
    return result


def summarize(data):
    routing = check(data)
    radial = sum(r[0] for r in routing.values())
    fallback = sum(r[1] for r in routing.values())
    ci = bootstrap(data)
    by_motion = {
        k: aggregate([r for r in data if k == "all" or r["motion"] == k])
        for k in ("all", "camera", "light", "joint")
    }
    b = by_motion["all"]["bounded"]
    gates = dict(
        enough_selected=radial >= 6,
        per_path=b["exceeded"] == 0,
        pooled_highlight=b["h"]["gain_vs_guarded"] >= 1,
        pooled_temporal=b["t"]["gain_vs_guarded"] >= 0,
        interval_highlight=ci["bounded_vs_guarded_h"][0] >= 1,
        interval_temporal=ci["bounded_vs_guarded_t"][0] >= 0,
    )
    return dict(
        materials=len(routing),
        paths=len(data),
        radial=radial,
        overrides=fallback,
        project_radial=radial - fallback,
        seed=SEED,
        draws=DRAWS,
        gain_interval_percent=ci,
        by_motion=by_motion,
        gates=gates,
        decision="insufficient"
        if radial < 6
        else "experiment only"
        if not all(gates.values())
        else "opt-in review",
    )


def timing(work):
    costs = {}
    for size, phase, count in ((1024, "paired", 24), (4096, "4k", 1)):
        table = read(work / f"payloads-{phase}/pairs.json")
        jobs = list(table["records"].values())
        assert len(jobs) == count
        for j in jobs:
            c = j["candidate"]
            assert (
                c["width"] == c["height"] == size
                and c["total_ms"] >= c["read_compute_ms"] > 0
            )
            assert (
                j["job_ms"] >= j["bake_ms"] > 0
                and 0 <= c["changed"] < size * size // 3 + 1
            )
        costs[str(size)] = dict(
            threads=table["threads"],
            count=count,
            median_bake_ms=median(j["bake_ms"] for j in jobs),
            median_job_ms=median(j["job_ms"] for j in jobs),
            median_additional_ms=median(j["candidate"]["total_ms"] for j in jobs),
            median_job_plus_post_ms=median(
                j["job_ms"] + j["candidate"]["total_ms"] for j in jobs
            ),
            changed_texels=sum(j["candidate"]["changed"] for j in jobs),
        )
    return costs


def save(work, out):
    data = list(observations(work))
    results = summarize(data)
    costs = timing(work)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "measures.csv").open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(data)
    for name, obj in (("results", results), ("cost", costs)):
        with (out / (name + ".json")).open("x") as f:
            f.write(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    print(results["decision"], results["gates"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    save(a.work, a.out)
