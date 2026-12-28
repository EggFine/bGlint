"""Check a single adapter's raw device matrix, island evidence and Vulkan cost rows offline."""

import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path

from device_matrix import MATERIALS, MESHES, ROOT
from timing_report import SOFTWARE, merge, validate


def require(value, reason):
    if not value:
        raise ValueError(reason)


def compute(file, software):
    with file.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["backend"] == "vulkan"]
    require(
        len(rows) == 6
        and {(int(r["size"]), r["method"]) for r in rows}
        == {
            (size, method)
            for size in (4096, 8192)
            for method in ("box", "vmf", "hierarchical")
        },
        "Missing Vulkan costs",
    )
    require(
        len({(r["device"], r["driver"]) for r in rows}) == 1, "Mixed Vulkan adapters"
    )
    for r in rows:
        require(
            r["device"].strip()
            and r["driver"].strip()
            and r["software"] == str(software)
            and (software or not SOFTWARE.search(r["device"])),
            "Unexpected Vulkan renderer",
        )
        require(
            all(
                math.isfinite(float(r[k])) and float(r[k]) > 0
                for k in (
                    "host_bake_ms",
                    "dispatch_ms",
                    "wait_ms",
                    "submissions",
                    "elapsed_s",
                    "peak_rss_kib",
                    "bytes",
                )
            ),
            "Missing dispatch or wait cost",
        )
    return rows


def controls():
    pairs = {}
    for name, manifest, radial, motion in MATERIALS:
        table = {
            line.split()[0]: line.split()[1]
            for line in (ROOT / manifest).read_text().splitlines()
        }
        pairs[tuple(table[name + s] for s in ("_nor_gl.png", "_Rough.png"))] = (
            name,
            radial,
            motion,
        )
    return pairs


def collect(folder, uv, vk, kind, meshes):
    software = kind == "software"
    runtime = json.loads(uv.read_bytes())
    last = runtime["max_lod"]
    require(
        last >= 1
        and runtime["device_class"] == kind
        and runtime["native_af"] == 4
        and runtime["atlas_taps"] == 8
        and runtime["native_checks"] == 16 * (2 * last + 1)
        and runtime["checks"] == 16 * (4 * last + 6)
        and runtime["actual_renderer"] == runtime["renderer"],
        "Incomplete chart evidence",
    )
    summary = json.loads((folder / "summary.json").read_bytes())
    require(not summary["rejected"], "Rejected launches")
    files = sorted(p for p in folder.glob("*.json") if p.name != "summary.json")
    pairs = controls()
    seen = set()
    counts = {}
    origins = set()
    sources = {}
    for path in files:
        d = json.loads(path.read_bytes())
        validate(d, not software)
        require(
            d["clock"] == "EXT_disjoint_timer_query_webgl2"
            and d["software_renderer_detected"] is software
            and bool(SOFTWARE.search(d["renderer"])) == software
            and d["renderer"] == runtime["renderer"]
            and d["chromium_version"] == runtime["chromium_version"],
            "Mismatched browser, renderer or clock",
        )
        name, radial, motion = pairs[tuple(d["input_sha256"])]
        require(
            d["motion_path"] == motion
            and d["guard_radial"] is radial
            and d["mesh"] in meshes
            and d["repeat"] == 2
            and d["anisotropy"] == 4
            and d["texture_size"] == [1024, 1024]
            and (software or d["device_class"] == kind),
            "Invalid workload or device class",
        )
        role = d["route"]
        expected = (
            "radial" if role == "radial" or role == "guarded" and radial else d["left"]
        )
        require(
            role in ("single", "radial", "guarded") and d["right"] == expected,
            "Decoder mismatch",
        )
        require(d["launch"] not in seen, "Duplicate launch")
        seen.add(d["launch"])
        origins.add(
            (
                d["version"],
                d["studio_sha256"],
                d["os"],
                d["power"],
                d["driver_reported_by_operator"],
            )
        )
        require(sources.setdefault(name, d["bake_key"]) == d["bake_key"], "Mixed bakes")
        key = (name, d["mesh"], role)
        counts[key] = counts.get(key, 0) + 1
    require(
        len(origins) == 1
        and len(counts) == len(meshes) * 9
        and min(counts.values()) >= 3,
        "Missing launches or inconsistent conditions",
    )
    result = merge(files)
    if software:
        require(
            not result["groups"] and len(result["rejected"]) == len(files),
            "Software must be excluded",
        )
    else:
        require(
            not result["rejected"]
            and len(result["groups"]) == len(meshes) * 3
            and all(g["status"] != "missing runs" for g in result["groups"]),
            "Incomplete device results",
        )
    groups = result["groups"]
    return dict(
        device_class=kind,
        renderer=runtime["renderer"],
        launches=len(files),
        measurements=24 * len(files),
        warmups=4 * len(files),
        meshes=meshes,
        chart=runtime,
        vulkan=compute(vk, software),
        groups=groups,
        disposition="software only"
        if software
        else "within budget"
        if all(g["status"] == "within budget" for g in groups)
        else "manual",
        evidence_sha256={
            p.name: sha256(p.read_bytes()).hexdigest() for p in files + [uv, vk]
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "uv", "vk", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--device-class", choices=("integrated", "discrete", "software"), required=True
    )
    parser.add_argument(
        "--same-adapter",
        action="store_true",
        help="Operator confirmed Vulkan and WebGL ran on the same physical adapter",
    )
    parser.add_argument("--mesh", nargs="+", choices=MESHES, default=MESHES)
    args = parser.parse_args()
    if args.device_class != "software" and not args.same_adapter:
        parser.error(
            "Confirm the same physical adapter after checking both renderer IDs"
        )
    try:
        report = collect(args.matrix, args.uv, args.vk, args.device_class, args.mesh)
        with args.out.open("x", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
        print(report["disposition"], report["launches"], "launches")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))
