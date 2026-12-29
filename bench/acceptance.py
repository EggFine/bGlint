"""Recompute the selected local readiness record. No publishing or network calls."""

import argparse
import csv
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from device_report import MESHES, collect, compute, require
from timing_report import SOFTWARE

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
VERSION = "2.12.0"
SERIES = {VERSION: "v212", "2.16.0": "v216"}
KINDS = ("integrated", "discrete")
sys.path.insert(0, str(ROOT / "tools"))
import bglint_trial as trial


def table(path):
    with (DOCS / path).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def compatibility(version=VERSION):
    series = SERIES[version]
    replay = table(series + "/replay.csv")
    require(
        len(replay) == 27
        and replay == table("v28/replay.csv")
        and all(
            r["probes"] == "96" and r["identical_mip_payloads"] == "11" for r in replay
        ),
        "Guarded replay differs from the historical controls",
    )
    reference = table("v28/compatibility.csv")
    require(
        len(reference) == 22
        and len({(r["method"], r["layout"], r["flags"]) for r in reference}) == 18,
        "Invalid legacy reference",
    )
    for file, previous in [("compatibility.csv", "2.0.0"), ("since28.csv", "2.8.0")]:
        data = table(series + "/" + file)
        require(
            data == [dict(r, old=previous, new=version) for r in reference],
            "Legacy payload changed",
        )
    return {
        "materials": len(replay),
        "mip_levels": sum(int(r["identical_mip_payloads"]) for r in replay),
        "configurations": 18,
        "outputs": len(reference),
        "baselines": ["2.0.0", "2.8.0"],
    }


def experiments():
    """Recompute the study verdict separately from the default product tests."""
    from holdout_report import summarize
    from light_report import eligible

    batch = table("v29/delivery.csv")
    imports = table("v29/imports.csv")
    reviews = table("v29/motion.csv")
    require(
        len(batch) == len({(r["suite"], r["material"]) for r in batch}) == 100,
        "Missing delivery rows",
    )
    require(
        len(imports) == 8
        and not any(int(r[k]) for r in imports for k in ("missed", "excess", "wrong")),
        "Invalid bake replay",
    )
    require(
        len(reviews) == 10
        and all(
            int(r["measured"]) + int(r["reused"]) == 50
            and int(r["wrong"]) == int(r["inconclusive"]) == 0
            for r in reviews
        ),
        "Invalid review history",
    )
    for r in batch:
        fallback = r["candidate"] == "exceeded"
        require(
            r["candidate"] in ("pass", "exceeded")
            and int(r["manual"]) == int(fallback)
            and r["delivered"] == ("glintSingle" if fallback else r["guarded"]),
            "Unexpected release choice",
        )
    controls = table("v210/measurements.csv")
    require(len(controls) == 72 and eligible(controls), "Missing control evidence")
    outcomes = summarize(table("v211/measures.csv"))
    require(
        outcomes == json.loads((DOCS / "v211/results.json").read_bytes()),
        "Stale holdout results",
    )
    return {
        "batch": {
            "materials": len(batch),
            "guarded_radial": sum(r["guarded"] == "glintRadial" for r in batch),
            "candidate_exceeded": sum(r["candidate"] == "exceeded" for r in batch),
            "selected_exceeded_before_override": sum(
                r["guarded"] == "glintRadial" and r["candidate"] == "exceeded"
                for r in batch
            ),
            "manual_overrides": sum(int(r["manual"]) for r in batch),
            "new_checks": sum(int(r["measured"]) for r in reviews),
            "reused_checks": sum(int(r["reused"]) for r in reviews),
        },
        "light": {
            "controls": len(controls),
            "adjacent_pairs": sum(int(r["frames"]) - 1 for r in controls),
        },
        "bounded": {
            k: outcomes[k]
            for k in ("decision", "gates", "materials", "paths", "radial", "overrides")
        },
        "defaults_changed": False,
    }


def review216():
    from sweep_decision import assess
    from sweep_result import audit

    study = assess(DOCS / "v214")
    require(
        study == json.loads((DOCS / "v214/decision.json").read_bytes()),
        "Changed sweep result",
    )
    rows = table("v213/motion.csv")
    history = table("v29/motion.csv")
    require(len(rows) == len(history) == 10, "Incomplete checkpoint replay")
    for row, baseline in zip(rows, history):
        require(
            all(row[k] == v for k, v in baseline.items() if k != "seconds"),
            "Changed review coverage or verdicts",
        )
    recover = json.loads((DOCS / "v213/crash.json").read_bytes())
    require(
        [
            recover[k]
            for k in (
                "complete",
                "saved_before_exit",
                "remeasured",
                "remeasured_after_corruption",
            )
        ]
        == [4, 2, 2, 1]
        and recover["blocked_after_resume"]
        and recover["blocked_after_damage"]
        and len(recover["old_release"]) == 3,
        "Invalid interruption or rollback",
    )
    trial_result = audit()
    require(
        study["solver_admitted"]
        and not trial_result["quality"]["upper_bound_clears_target"],
        "Revisit trial decision",
    )
    rollback = json.loads((DOCS / "v216/upgrade.json").read_bytes())
    require(
        rollback["versions"] == ["2.12.0", "2.16.0"]
        and all(rollback[k] for k in ("blocked", "unchanged", "restored", "cross_read"))
        and rollback["plan"] == [3, 3]
        and rollback["remeasured"] == 3,
        "Upgrade test incomplete",
    )
    return {
        "batch": {
            "checks": sum(int(r["measured"]) + int(r["reused"]) for r in rows),
            "measured": sum(int(r["measured"]) for r in rows),
            "reused": sum(int(r["reused"]) for r in rows),
            "recovered": recover["saved_before_exit"],
            "damaged_remeasured": recover["remeasured_after_corruption"],
        },
        "sweep": study,
        "trial": trial_result,
        "upgrade": rollback,
        "independent_trial": "not opened",
        "defaults_changed": False,
    }


def software(version=VERSION):
    series = SERIES[version]
    uv = json.loads((DOCS / series / "software-uv.json").read_bytes())
    require(
        uv["device_class"] == "software"
        and SOFTWARE.search(uv["renderer"])
        and uv["actual_renderer"] == uv["renderer"]
        and uv["native_af"] == 4
        and uv["atlas_taps"] == 8
        and uv["max_lod"] == 4
        and uv["checks"] == 352
        and uv["native_checks"] == 144,
        "Missing software chart coverage",
    )
    vk = compute(DOCS / series / "software-vk.csv", True)
    for r in vk:
        size = int(r["size"])
        require(
            int(r["levels"]) == size.bit_length()
            and int(r["bytes"]) > 4 * size * size
            and int(r["submissions"]) > 0,
            "Incomplete Vulkan chain",
        )
    if version == "2.16.0":
        data = table(series + "/software-vk.csv")
        cpu = [r for r in data if r["backend"] == "cpu"]
        require(
            len(data) == 10
            and len(cpu) == 4
            and {(int(r["size"]), r["method"]) for r in cpu}
            == {(size, mode) for size in (4096, 8192) for mode in ("box", "vmf")},
            "Missing CPU format control",
        )
        for size in (4096, 8192):
            sample = [r for r in data if int(r["size"]) == size]
            require(
                len({int(r["bytes"]) for r in sample}) == 1
                and all(int(r["levels"]) == size.bit_length() for r in sample),
                "Different texture budgets",
            )
    historical = DOCS / "v27"
    archived = collect(
        historical / "software",
        historical / "software-uv.json",
        historical / "software-vk.csv",
        "software",
        ["plane"],
    )
    require(
        archived["measurements"] == 648 and not archived["groups"],
        "Software timing must be excluded",
    )
    return {
        "chart_checks": uv["checks"],
        "native_checks": uv["native_checks"],
        "max_lod": uv["max_lod"],
        "vulkan_cases": len(vk),
        **({"cpu_cases": len(cpu)} if version == "2.16.0" else {}),
        "historical_timing_version": "2.7.0",
        "historical_pairs_excluded": archived["measurements"],
        "physical_pairs": 0,
    }


def device(folder, kind, meshes, studio, version=VERSION):
    """Require the operator's matched WebGL and Vulkan paths, not a summary verdict."""
    raw = folder / "matrix"
    data = collect(raw, folder / "islands.json", folder / "cost/vk.csv", kind, meshes)
    runs = set()
    # Match the normalized text digest used by measure_timing, including on Windows.
    digest = sha256(studio.read_text(encoding="utf-8").encode()).hexdigest()
    for path in raw.glob("*.json"):
        if path.name == "summary.json":
            continue
        run = json.loads(path.read_bytes())
        require(
            run["version"] == version and run["studio_sha256"] == digest,
            "Wrong Studio build",
        )
        runs.add(run["launch"])
    require(len(runs) == data["launches"], "Reused browser launch")
    return (
        {
            "status": data["disposition"],
            "launches": len(runs),
            "measurements": data["measurements"],
            "warmups": data["warmups"],
            "group_status": dict(Counter(g["status"] for g in data["groups"])),
        },
        runs,
        (data["renderer"], data["vulkan"][0]["device"]),
    )


def hardware(folders, meshes, studio, confirmed, version=VERSION):
    require(
        meshes and set(meshes) <= set(MESHES) and len(meshes) == len(set(meshes)),
        "Choose distinct meshes",
    )
    require(set(folders) <= set(KINDS), "Unknown GPU class")
    if folders:
        require(
            confirmed and studio,
            "Confirm the same physical WebGL/Vulkan adapter within each supplied class and provide the tested Studio",
        )
    seen = set()
    adapters = set()
    devices = {kind: {"status": "pending"} for kind in KINDS}
    for kind, folder in folders.items():
        devices[kind], runs, identity = device(folder, kind, meshes, studio, version)
        require(
            not seen.intersection(runs) and identity not in adapters,
            "Repeated adapter or shared launches across GPU classes",
        )
        seen.update(runs)
        adapters.add(identity)
    statuses = {v["status"] for v in devices.values()}
    status = (
        "manual"
        if "manual" in statuses
        else "pending"
        if "pending" in statuses
        else "within budget"
    )
    return {
        "status": status,
        "tested_meshes": meshes if folders else [],
        "devices": devices,
    }


def evaluate(folders, meshes, studio, confirmed, records, reviewed, version=VERSION):
    tests = hardware(folders, meshes, studio, confirmed, version)
    events = [trial.load(p) for p in records]
    require(not events or reviewed, "Independent team review is required")
    require(all(e["version"] == version for e in events), "Do not mix trial versions")
    use = trial.summarize(events, trial.reviewed_teams(reviewed))
    return {
        "version": version,
        "compatibility": compatibility(version),
        "studies": experiments() if version == VERSION else review216(),
        "software": software(version),
        "hardware": tests,
        "usage": use,
        "usage_status": "target met"
        if use["target_met"]
        else "insufficient evidence"
        if use["reviewed_teams"]
        else "pending",
        "eligible_for_owner_review": tests["status"] == "within budget"
        and use["target_met"],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--version",
        choices=tuple(SERIES),
        default=VERSION,
        help="Audit a specific evidence directory (default 2.12.0)",
    )
    for kind in KINDS:
        p.add_argument(
            "--" + kind,
            type=Path,
            help="Folder with matrix/, islands.json and cost/vk.csv",
        )
    p.add_argument("--mesh", nargs="+", choices=MESHES, default=MESHES)
    p.add_argument("--studio", type=Path)
    p.add_argument(
        "--same-adapter",
        action="store_true",
        help="Operator verified WebGL and Vulkan identity for each supplied class",
    )
    p.add_argument(
        "--reviewed", type=Path, help="Owner-reviewed team tokens, one per line"
    )
    p.add_argument("--record", type=Path, action="append", default=[])
    a = p.parse_args()
    try:
        results = evaluate(
            {kind: getattr(a, kind) for kind in KINDS if getattr(a, kind)},
            a.mesh,
            a.studio,
            a.same_adapter,
            a.record,
            a.reviewed,
            a.version,
        )
        with a.out.open("x", encoding="utf-8") as f:
            f.write(json.dumps(results, indent=2, allow_nan=False) + "\n")
        print(
            "Physical GPUs",
            results["hardware"]["status"],
            "– external use",
            results["usage_status"],
        )
    except (
        IndexError,
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
        OSError,
    ) as exc:
        p.error(str(exc))
