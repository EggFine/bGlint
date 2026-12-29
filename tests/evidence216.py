"""Check the local 2.16 acceptance tables or audit the companion raw evidence."""

import argparse
import csv
import itertools
import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "bench"), str(ROOT / "tools")]
import acceptance
import bglint_verify as verify
import sweep_result
from sweep_decision import require

DOCS = ROOT / "docs"


def read(p):
    return json.loads(p.read_bytes())


def reviews(raw):
    count = hits = 0
    with (DOCS / "v213/motion.csv").open() as f:
        for record in csv.DictReader(f):
            phase = record["phase"]
            suite = record["suite"]
            review = verify.snapshot(raw / "reviews" / suite / (phase + ".json"))
            history = verify.snapshot(raw / "original" / suite / (phase + ".json"))
            require(
                review["tracks"] == history["tracks"] and not review["published"], phase
            )
            previous = {j["name"]: j for j in history["jobs"]}
            require(len(previous) == len(review["jobs"]) == 50, phase)
            used = 0
            for job in review["jobs"]:
                prior = previous.pop(job["name"])
                require(
                    all(
                        job[k] == prior[k]
                        for k in (
                            "binding",
                            "layout",
                            "decoder",
                            "manual_single",
                            "status",
                            "texture",
                        )
                        if k in job or k in prior
                    ),
                    phase,
                )
                (c,) = job["checks"]
                (old,) = prior["checks"]
                require(
                    c["reused"] == old["reused"] and c["status"] == old["status"],
                    job["name"],
                )
                used += c["reused"]
                for a, b in zip(c["runs"], old["runs"], strict=True):
                    require(
                        (a["covered"], a["overlap"]) == (b["covered"], b["overlap"]),
                        job["name"],
                    )
                    for field in ("log_rmse", "delta_log_rmse"):
                        for x, y in zip(a[field], b[field], strict=True):
                            require(
                                math.isclose(x, y, rel_tol=1e-4, abs_tol=1e-9),
                                job["name"],
                            )
            require(used == int(record["reused"]), phase)
            count += 50
            hits += used
    require((count, hits) == (500, 278), "Unexpected review workload")
    directory = raw / "crash"
    first, continued, repaired = [
        verify.snapshot(directory / (name + ".json"))
        for name in ("success", "continued", "repaired")
    ]
    require(
        first["published"] and repaired["published"] and not continued["published"],
        "Wrong policy",
    )

    def trace(doc):
        return [
            (c["key"], c["sha256"], c["status"])
            for j in doc["jobs"]
            for c in j["checks"]
        ]

    require(
        trace(first) == trace(continued) == trace(repaired),
        "Recovered readings changed",
    )
    require(
        [
            sum(c["reused"] for j in d["jobs"] for c in j["checks"])
            for d in (first, continued, repaired)
        ]
        == [0, 2, 3],
        "Wrong hit count",
    )
    require(
        read(directory / "offline.json")["measurements"] == [2, 4]
        and read(directory / "plan.json")["measurements"] == [2, 2],
        "Wrong plan",
    )
    require(
        read(directory / "audit.json") == read(DOCS / "v213/crash.json"),
        "Damaged recovery record",
    )
    require(
        any(
            c["reused"] and c["status"] == "exceeded"
            for j in continued["jobs"]
            for c in j["checks"]
        ),
        "Missing failure",
    )
    for a, b in zip(first["jobs"], repaired["jobs"], strict=True):
        require(
            a["layout"] == b["layout"] and a["texture"] == b["texture"],
            "Recovered layout",
        )
    print(
        "Verified 500 decisions, two interrupted materials and one damaged checkpoint"
    )


def legacy(raw):
    with (DOCS / "v216/replay.csv").open() as f:
        for r in csv.DictReader(f):
            o, n = [
                read(raw / "legacy" / (r["material"] + "--" + tag + ".json"))
                for tag in ("2.0.0", "2.16.0")
            ]
            require(
                o["layout"] == n["layout"] == r["layout"]
                and len(o["inspection"]["probes"]) == 96,
                r,
            )
            require(all(n["inspection"][k] == v for k, v in o["inspection"].items()), r)


def compare_csv(a, b):
    with a.open() as f, b.open() as g:
        for u, v in zip(csv.DictReader(f), csv.DictReader(g), strict=True):
            require(u.keys() == v.keys(), "CSV schema changed")
            for key, x in u.items():
                if x != v[key]:
                    require(
                        math.isclose(
                            float(x), float(v[key]), rel_tol=1e-9, abs_tol=1e-12
                        ),
                        key,
                    )


def measures(raw):
    import explicit214
    import sweep_report

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        explicit214.report(raw / "explicit", folder / "explicit.csv")
        sweep_report.process(raw / "sweep", folder)
        for file in folder.glob("*.csv"):
            compare_csv(file, DOCS / "v214" / file.name)


def verify_rollback(raw):
    folder = raw / "upgrade"
    result = read(folder / "audit.json")
    require(result == read(DOCS / "v216/upgrade.json"), "Changed upgrade record")
    old, failed, new = [
        verify.snapshot(folder / (tag + ".json"))
        for tag in ("previous", "failed", "current")
    ]
    require(
        old["published"] and new["published"] and not failed["published"],
        "Incorrect upgrade policy",
    )
    require(failed["jobs"][0]["status"] == "inconclusive", "Damaged input accepted")
    require(
        old["jobs"][0]["texture"] == result["previous"]["waves.ktx2"],
        "Wrong previous file",
    )
    require(
        old["tracks"] == new["tracks"]
        and all(
            old["backend"][k] != new["backend"][k]
            for k in ("studio", "cli", "validator")
        ),
        "Invalid cross-version comparison",
    )
    require(
        len(new["jobs"][0]["checks"]) == 3
        and all(not x["reused"] for x in new["jobs"][0]["checks"]),
        "Reused obsolete measurements",
    )


def historical_bound():
    # The 2.6 radial comparison admits ten materials. Enumerate all
    # 1,024 combinations independently of the new study's greedy calculation.
    rows = []
    by_material = {}
    for r in sweep_result.original().values():
        rows.append(
            {
                **r,
                "single_h": r["single_log"],
                "trial_h": r["radial_log"],
                "single_t": r["single_delta"],
                "trial_t": r["radial_delta"],
            }
        )
        by_material.setdefault(r["material"], []).append(r)
    feasible = []
    for group in by_material.values():
        choices = [math.fsum(float(r["single_log"]) for r in group)]
        if all(r["status"] == "pass" for r in group):
            choices.append(math.fsum(float(r["radial_log"]) for r in group))
        feasible.append(choices)
    combinations = [math.fsum(terms) for terms in itertools.product(*feasible)]
    _, reference = sweep_result.decide(rows)
    require(
        len(combinations) == 1024
        and reference["bound_adoptions"] == 8
        and not reference["upper_bound_clears_target"]
        and math.isclose(
            min(combinations), reference["sums"]["bound"]["h"], rel_tol=1e-14
        ),
        "Historical whole-material bound was not reproduced",
    )


def study_checks():
    # A damaged measurement may never silently raise the attainable bound.
    rows = sweep_result.read(DOCS / "v215", "measures.csv")

    def rejects(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError("Corrupt study was accepted")

    rejects(sweep_result.decide, rows[1:])
    rejects(sweep_result.decide, [rows[0], *rows[:-1]])
    for field, value in (
        ("trial_t", "nan"),
        ("single_h", "0"),
        ("trial_h", "-0.1"),
        ("covered", "0"),
        ("status", "missing"),
    ):
        rejects(sweep_result.decide, [dict(rows[0], **{field: value}), *rows[1:]])
    costs = read(DOCS / "v215/cost1024.json")["runs"]
    rejects(sweep_result.summarize, costs[:-1])
    rejects(sweep_result.summarize, [costs[1], costs[0], *costs[2:]])
    for field, value in (
        ("seconds", 0),
        ("peak_kib", -1),
        ("sha256", "0" * 64),
        ("mip_bytes", [1]),
    ):
        rejects(sweep_result.summarize, [dict(costs[0], **{field: value}), *costs[1:]])


def quality(raw):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        sweep_result.products(raw / "quality", folder)
        for file in ("bindings.json", "result.json"):
            require(
                read(folder / file) == read(DOCS / "v215" / file),
                "Mismatched trial " + file,
            )
        for file in ("materials.csv", "measures.csv"):
            compare_csv(folder / file, DOCS / "v215" / file)
    print("Recomputed both errors from 288 paired, 12-pose readbacks")


def studio(raw):
    with (DOCS / "v214/sweeps.csv").open() as f:
        rows = {(r["material"], r["track"]): r for r in csv.DictReader(f)}
    for version in ("214", "216"):
        hits = set()
        for item in read(raw / ("studio" + version + ".json")):
            key = item["material"], item["track"]
            expected = rows[key]
            require(
                int(expected["worst_end"]) == item["worst_end"], "Wrong worst frame"
            )
            for k in ("mean_only_h", "varying_only_h"):
                require(abs(float(expected[k]) - item[k]) < 1e-10, k)
            hits.add(key)
        require(len(hits) == 8, "Incomplete Studio replay")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path)
    p.add_argument(
        "--sweep",
        type=Path,
        help="Decompressed raw sweeps, including explicit reads. Needs NumPy.",
    )
    args = p.parse_args()
    if not __debug__:
        p.error("Enable Python assertions")
    local = acceptance.evaluate(
        {}, acceptance.MESHES, None, False, [], None, version="2.16.0"
    )
    require(local == read(DOCS / "v216/local.json"), "Changed acceptance record")
    require(
        local["hardware"]["status"] == local["usage_status"] == "pending",
        "Unsupported claims",
    )
    historical_bound()
    study_checks()
    if args.evidence:
        reviews(args.evidence)
        legacy(args.evidence)
        verify_rollback(args.evidence)
        quality(args.evidence)
        studio(args.evidence)
    if args.sweep:
        measures(args.sweep)
    print("Verified bGlint 2.16 local evidence")


if __name__ == "__main__":
    main()
