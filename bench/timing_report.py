"""Check an exported Studio timing report and recompute statistics from paired samples."""

import argparse
import json
from math import isclose, isfinite, pi, sin
from pathlib import Path
import re
from statistics import median

GPU = "EXT_disjoint_timer_query_webgl2"
SYNC = "cpu_sync_readpixels"
SOFTWARE = re.compile(
    r"swiftshader|llvmpipe|softpipe|software|microsoft basic render|\bwarp\b|lavapipe",
    re.I,
)


def renderer_identified(name):
    return isinstance(name, str) and name.strip().lower() not in (
        "",
        "webkit webgl",
        "webgl",
        "unknown",
        "masked",
    )


def validate(data, require_device_timer=False):
    clock = data["clock"]
    if (
        clock not in (GPU, SYNC)
        or (data["sync_ms"] if clock == GPU else data["gpu_ms"]) is not None
    ):
        raise ValueError("Ambiguous or unknown clock")
    software = data["software_renderer_detected"] or SOFTWARE.search(data["renderer"])
    if require_device_timer and (
        clock != GPU or software or not renderer_identified(data["renderer"])
    ):
        raise ValueError(
            "Requires a device timer and an identified renderer without known software markers"
        )
    if (
        data["lighting"] != "direct"
        or data["environment"]
        or data["taa"]
        or data["framebuffer"] != "RGBA8"
        or data["resolution"] != [960, 540]
    ):
        raise ValueError("Unexpected render pass")
    path = data["camera_yaw_pitch_radians"]
    pairs = data["pairs"]
    if (
        len(path) != 24
        or len(pairs) != 24
        or data["warmup_pairs"] != 4
        or not 0 <= data["discarded_pairs"] <= 4
    ):
        raise ValueError("Wrong sample count")
    motion = data.get("motion_path", "camera")
    lights = data.get("light_path_degrees", [data["light_degrees"]] * 24)
    if motion not in ("camera", "light") or len(lights) != 24:
        raise ValueError("Unexpected timing path")
    for i, (pose, pair) in enumerate(zip(path, pairs)):
        t = i / 23
        if len(pose) != 2 or not all(
            type(x) in (int, float) and isfinite(x) for x in pose
        ):
            raise ValueError(f"Invalid camera pose {i}")
        light = -148 + 180 * t if motion == "light" else data["light_degrees"]
        if type(lights[i]) not in (int, float) or not isclose(
            lights[i], light, abs_tol=1e-9
        ):
            raise ValueError(f"Invalid light sample {i}")
        if motion == "light":
            t = 0
        if not isclose(pose[0], path[0][0] + 0.32 * t, abs_tol=1e-9) or not isclose(
            pose[1], path[0][1] + 0.045 * sin(pi * t), abs_tol=1e-9
        ):
            raise ValueError(f"Unexpected camera pose {i}")
        if pair["left_first"] is not (i % 2 == 0) or len(pair["ms"]) != 2:
            raise ValueError(f"Invalid pairing {i}")
        if not all(
            type(v) in (float, int) and isfinite(v) and v > 0 for v in pair["ms"]
        ):
            raise ValueError(f"Invalid timing {i}")
    stats = data["gpu_ms"] if clock == GPU else data["sync_ms"]
    if len(stats) != 2:
        raise ValueError("Missing comparison")
    for i, side in enumerate(stats):
        times = sorted(pair["ms"][i] for pair in pairs)
        if not isclose(side["median_ms"], median(times)) or not isclose(
            side["p95_ms"], times[22]
        ):
            raise ValueError("Reported and measured statistics disagree")
    return stats


def merge(files):
    """Require three independent launches of each role in exactly matched conditions."""
    from collections import defaultdict
    from math import ceil

    keys = "version renderer chromium_version os driver_reported_by_operator device_class power resolution mesh texture_size input_sha256 left guard_radial repeat anisotropy light_degrees distance camera_yaw_pitch_radians".split()
    keys += ["motion_path", "light_path_degrees", "studio_sha256", "bake_key"]
    groups = defaultdict(lambda: defaultdict(list))
    invalid = []
    seen = set()
    for path in files:
        try:
            d = json.loads(path.read_bytes())
            validate(d, True)
            if (
                d["mesh"] not in ("sphere", "bottle", "ring", "plane")
                or d["anisotropy"] != 4
                or d["repeat"] != 2
                or d["light_degrees"] != 32
                or len(d["texture_size"]) != 2
                or any(
                    type(k) is not int or not 1 <= k <= 8192 for k in d["texture_size"]
                )
            ):
                raise ValueError("Unexpected device workload")
            if any(
                not isinstance(d[k], str) or not d[k].strip()
                for k in (
                    "launch",
                    "driver_reported_by_operator",
                    "os",
                    "power",
                    "chromium_version",
                    "version",
                )
            ):
                raise ValueError("Missing conditions")
            if (
                d["device_class"] not in ("integrated", "discrete")
                or d["compression"] is not None
            ):
                raise ValueError("Unsupported device class or compressed comparison")
            if len(d["input_sha256"]) != 2 or not all(
                re.fullmatch("[0-9a-f]{64}", h) for h in d["input_sha256"]
            ):
                raise ValueError("Invalid pair of input hashes")
            if (
                d["route"] not in ("single", "radial", "guarded")
                or type(d["guard_radial"]) is not bool
            ):
                raise ValueError("Unknown comparison")
            expected = (
                "radial"
                if d["route"] == "radial"
                or (d["route"] == "guarded" and d["guard_radial"])
                else d["left"]
            )
            if (
                d["left"] not in ("box", "vmf", "fit", "joint", "refine")
                or d["right"] != expected
            ):
                raise ValueError("Inconsistent routing")
            d.setdefault("motion_path", "camera")
            d.setdefault("light_path_degrees", [d["light_degrees"]] * 24)
            for k in ("bake_key", "studio_sha256"):
                d.setdefault(k, "legacy")
            key = json.dumps({k: d[k] for k in keys}, allow_nan=False)
            if d["launch"] in seen:
                raise ValueError("Duplicate browser launch")
            seen.add(d["launch"])
            groups[key][d["route"]].append(d)
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            OSError,
            AttributeError,
            OverflowError,
        ) as e:
            invalid.append({"file": path.name, "reason": str(e)})
    results = []
    for key, buckets in groups.items():
        info = json.loads(key)
        info.pop("camera_yaw_pitch_radians")
        results.append(info)
        info["runs"] = {r: len(buckets[r]) for r in ("single", "radial", "guarded")}
        if min(info["runs"].values()) < 3:
            info["status"] = "missing runs"
            continue
        for role, runs in buckets.items():
            pairs = [p["ms"] for run in runs for p in run["pairs"]]
            med, p95 = [], []
            for col in zip(*pairs):
                med.append(median(col))
                p95.append(sorted(col)[ceil(0.95 * len(col)) - 1])
            launches = [
                [
                    100 * (run["gpu_ms"][1][k] / run["gpu_ms"][0][k] - 1)
                    for k in ("median_ms", "p95_ms")
                ]
                for run in runs
            ]
            info[role] = {
                "run_overhead_pct": launches,
                "pairs": len(pairs),
                "discarded": sum(d["discarded_pairs"] for d in runs),
                "median_ms": med,
                "p95_ms": p95,
                "overhead_pct": [100 * (b / a - 1) for a, b in (med, p95)],
            }
        delta = info["guarded"]["overhead_pct"]
        noise = [
            max(abs(x) for x in column)
            for column in zip(*info["single"]["run_overhead_pct"])
        ]
        info["control_noise_pct"] = noise
        split = any(
            min(column) <= budget < max(column)
            for column, budget in zip(
                zip(*info["guarded"]["run_overhead_pct"]), (5, 10)
            )
        )
        info["status"] = (
            "inconclusive"
            if split
            or any(
                n >= abs(x) or abs(x - budget) <= n
                for n, x, budget in zip(noise, delta, (5, 10))
            )
            else "over budget"
            if delta[0] > 5 or delta[1] > 10
            else "within budget"
        )
    return {"rejected": invalid, "groups": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, nargs="+")
    parser.add_argument("--merge", action="store_true")
    parser.add_argument(
        "--require-device-timer",
        action="store_true",
        help="Reject CPU synchronization, hidden device names and known software renderers",
    )
    args = parser.parse_args()
    if args.merge:
        print(json.dumps(merge(args.report), indent=2))
        return
    if len(args.report) != 1:
        parser.error("Specify --merge for multiple reports")
    try:
        data = json.loads(args.report[0].read_text(encoding="utf-8"))
        stats = validate(data, args.require_device_timer)
    except (KeyError, ValueError, TypeError, IndexError, OSError) as e:
        parser.error(str(e))
    print(data["renderer"])
    print(
        data["clock"], "24 direct-light pairs", data["mesh"], "AF", data["anisotropy"]
    )
    for side, summary in zip(("left", "right"), stats):
        print(
            f"{side:<5} {data[side]:<14} median {summary['median_ms']:.3f} ms   P95 {summary['p95_ms']:.3f} ms"
        )


if __name__ == "__main__":
    main()
