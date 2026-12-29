"""Validate paired 2.15 readbacks and bound any safe whole-material choice."""

import argparse
import csv
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

from sweep_cost import PROCEDURAL, summarize
from sweep_decision import read, require
from sweep_protocol import DOCS, manifest

sys.path.insert(0, str(DOCS.parent / "tools"))
from bglint_verify import protocol, score

STUDY = DOCS / "v215"


def load(file):
    return json.loads(file.read_bytes())


def inputs():
    return {
        k: v
        for k, v, _ in (
            line.split()
            for line in (DOCS.parent / "bench/validation26.txt")
            .read_text()
            .splitlines()
        )
    }


def original():
    rows = [r for r in read(DOCS, "v26/measures.csv") if r["stage"] == "eval"]
    index = {(r["material"], r["track"]): r for r in rows}
    require(len(rows) == len(index) == 288, "Incomplete historical panel")
    return index


def collect(root):
    old = original()
    names = sorted({k[0] for k in old})
    require(
        len(names) == 24 and {p.stem for p in root.glob("*.json")} == set(names),
        "Incomplete development cohort",
    )
    tracks = protocol(load(DOCS / "v26/paths.json"))
    fixed = inputs()
    single = {
        r["material"]: r["single_sha256"] for r in manifest() if r["cohort"] == "2.6"
    }
    identities = set()
    pairs, rows = [], []
    for name in names:
        data = load(root / (name + ".json"))
        b = data["binding"]
        expected = [fixed[name + suffix] for suffix in ("_nor_gl.png", "_Rough.png")]
        require(
            b["material"] == name
            and b["inputs"] == expected
            and b["threads"] in range(1, 5),
            name,
        )
        require(
            all(
                re.fullmatch("[0-9a-f]{64}", value)
                for value in (b["tool"], data["studio"], b["single"], b["trial"])
            ),
            name,
        )
        require(
            b["single"] == single.get(name, b["single"])
            and 0 <= b["changed_mips"] <= 10,
            name,
        )
        require(
            data["decoders"] == ["glintSingle"] * 2
            and data["arms"] == ["auto-single", "angular"],
            "Decoder or arm mismatch",
        )
        pairs.append(b)
        for run, t in zip(data["paths"], tracks, strict=True):
            status = score(run, t)
            identities.add(
                (
                    run["version"],
                    run["renderer"],
                    data["browser"],
                    data["studio"],
                    b["tool"],
                    b["threads"],
                )
            )
            r = old[name, t["name"]]
            peak = r["peak"]
            require(
                run["version"] == "2.15.0"
                and "SwiftShader" in run["renderer"]
                and run["texture_size"] == [1024, 1024]
                and run["lighting"] == "direct GGX, F=1"
                and run["compression"] is None
                and run["peak_source"] is None
                and run["left"] == peak
                and run["right"] == ("refine" if peak == "joint" else "joint")
                and not run.get("diagnosis"),
                "Unexpected conventional comparison",
            )
            rows.append(
                {
                    "material": name,
                    "track": t["name"],
                    "motion": r["motion"],
                    "peak": peak,
                    "covered": run["covered"],
                    "overlap": run["overlap"],
                    "single_h": run["log_rmse"][0],
                    "trial_h": run["log_rmse"][1],
                    "single_t": run["delta_log_rmse"][0],
                    "trial_t": run["delta_log_rmse"][1],
                    "status": status,
                }
            )
    require(len(identities) == 1, "Mixed measurement environments")
    version, renderer, browser, studio, tool, threads = identities.pop()
    return rows, {
        "version": version,
        "renderer": renderer,
        "browser": browser,
        "studio": studio,
        "tool": tool,
        "threads": threads,
        "pairs": pairs,
    }


def gain(value, base):
    return 100 * (1 - value / base)


def decide(table):
    old = original()
    groups = defaultdict(list)
    worst = {}
    for item in table:
        key = item["material"], item["track"]
        require(key in old, "Unknown or repeated path")
        r = old.pop(key)
        require(
            (item["motion"], item["peak"], int(item["covered"]), int(item["overlap"]))
            == (r["motion"], r["peak"], int(r["covered"]), int(r["overlap"])),
            key,
        )
        record = {}
        exceeded = False
        for metric, field in (("h", "log"), ("t", "delta")):
            base, trial = (
                float(item[arm + "_" + metric]) for arm in ("single", "trial")
            )
            require(
                math.isfinite(trial)
                and trial >= 0
                and base >= 0
                and math.isclose(
                    base, float(r["single_" + field]), rel_tol=1e-9, abs_tol=1e-12
                ),
                key,
            )
            chosen = "radial" if int(r["guarded"]) else "single"
            record["single_" + metric] = base
            record["guarded_" + metric] = float(r[chosen + "_" + field])
            record["trial_" + metric] = trial
            exceeded |= trial > base * 1.01
            growth = 100 * (trial / base - 1) if base else (None if trial else 0)
            if metric not in worst or (
                worst[metric]["increase_pct"] is not None
                and (growth is None or growth > worst[metric]["increase_pct"])
            ):
                worst[metric] = {
                    "material": key[0],
                    "track": key[1],
                    "single": base,
                    "trial": trial,
                    "increase_pct": growth,
                }
        require(item["status"] == ("exceeded" if exceeded else "pass"), key)
        record["exceeded"] = exceeded
        groups[key[0]].append(record)
    require(not old and len(groups) == 24, "Incomplete trial")
    totals = []
    for name, records in sorted(groups.items()):
        require(len(records) == 12, name)
        row = {"material": name, "violations": sum(r["exceeded"] for r in records)}
        for k in records[0]:
            if k != "exceeded":
                row[k] = math.fsum(r[k] for r in records)
        row["use_trial"] = row["violations"] == 0 and row["trial_h"] < row["single_h"]
        for metric in ("h", "t"):
            row["bound_" + metric] = row[
                ("trial_" if row["use_trial"] else "single_") + metric
            ]
        totals.append(row)
    sums = {
        arm: {m: math.fsum(x[arm + "_" + m] for x in totals) for m in ("h", "t")}
        for arm in ("single", "guarded", "trial", "bound")
    }
    target = 0.99 * sums["guarded"]["h"]
    report = {
        "materials": len(totals),
        "paths": len(table),
        "violations": sum(x["violations"] for x in totals),
        "safe_materials": sum(not x["violations"] for x in totals),
        "bound_adoptions": sum(x["use_trial"] for x in totals),
        "sums": sums,
        "gain_pct": {
            arm + "_vs_" + base: {
                m: gain(sums[arm][m], sums[base][m]) for m in ("h", "t")
            }
            for arm in ("trial", "bound")
            for base in ("single", "guarded")
        },
        "required_h_gain_vs_single_pct": gain(target, sums["single"]["h"]),
        "upper_bound_clears_target": sums["bound"]["h"] <= target,
        "worst": worst,
    }
    return totals, report


def products(raw, out):
    rows, binding = collect(raw)
    totals, result = decide(rows)
    out.mkdir(parents=True, exist_ok=True)
    for name, values in (("measures", rows), ("materials", totals)):
        with (out / (name + ".csv")).open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(values[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(values)
    for name, value in (("bindings", binding), ("result", result)):
        with (out / (name + ".json")).open("x") as f:
            f.write(json.dumps(value, allow_nan=False, indent=2) + "\n")
    return result


def audit(study=STUDY):
    totals, result = decide(read(study, "measures.csv"))
    require(result == load(study / "result.json"), "Changed feasibility result")
    require(
        [{k: str(v) for k, v in x.items()} for x in totals]
        == read(study, "materials.csv"),
        "Changed material totals",
    )
    bindings = load(study / "bindings.json")
    require(
        [b["material"] for b in bindings["pairs"]] == [x["material"] for x in totals],
        "Missing bake identities",
    )
    fixed = inputs()
    for b in bindings["pairs"]:
        require(
            b["inputs"]
            == [
                fixed[b["material"] + suffix]
                for suffix in ("_nor_gl.png", "_Rough.png")
            ]
            and b["tool"] == bindings["tool"]
            and b["threads"] == bindings["threads"]
            and b["changed_mips"] in range(11),
            "Invalid trial binding",
        )
    controls = load(study / "controls.json")
    require(
        set(controls) == {"tiny", "forest_ground_05"}
        and all(
            set(r["unchanged_payloads"]) == {"auto", "fit", "guarded", "joint"}
            for r in controls.values()
        ),
        "Missing control",
    )
    costs = {}
    for size in (1024, 4096):
        data = load(study / f"cost{size}.json")
        expected = (
            PROCEDURAL
            if size == 4096
            else [
                fixed["forest_ground_05" + suffix]
                for suffix in ("_nor_gl.png", "_Rough.png")
            ]
        )
        require(
            data["inputs"] == expected
            and data["size"] == size
            and data["threads"] == 4
            and data["trial_sha256"] == bindings["tool"],
            "Wrong cost binding",
        )
        stats = summarize(data["runs"])
        require(stats == data["summary"], "Changed timing summary")
        require(
            data["runs"][0]["mip_bytes"]
            == [4 * (size >> i) ** 2 for i in range(size.bit_length())],
            "Incorrect byte budget",
        )
        if size == 1024:
            sample = next(
                p for p in bindings["pairs"] if p["material"] == "forest_ground_05"
            )
            require(
                sample["trial"]
                == data["runs"][1]["sha256"]
                == controls["forest_ground_05"]["angular"]
                and data["runs"][0]["sha256"]
                == controls["forest_ground_05"]["joint_and_zero"],
                "Thread-dependent trial bytes",
            )
        costs[str(size)] = stats
    return {"quality": result, "cost": costs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if bool(args.raw) != bool(args.out):
        parser.error("Provide both --raw and --out")
    print(
        json.dumps(
            products(args.raw, args.out) if args.raw else audit(),
            indent=2,
            allow_nan=False,
        )
    )
