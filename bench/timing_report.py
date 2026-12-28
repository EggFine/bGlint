"""Check an exported Studio timing report and recompute statistics from paired samples."""
import argparse
import json
from math import isclose, isfinite, pi, sin
from pathlib import Path
import re
from statistics import median

GPU = "EXT_disjoint_timer_query_webgl2"
SYNC = "cpu_sync_readpixels"
SOFTWARE = re.compile(r"swiftshader|llvmpipe|softpipe|software rasterizer|microsoft basic render", re.I)


def renderer_identified(name):
    return (isinstance(name, str) and name.strip().lower() not in
            ("", "webkit webgl", "webgl", "unknown", "masked"))


def validate(data, require_device_timer=False):
    clock = data["clock"]
    if clock not in (GPU, SYNC) or (data["sync_ms"] if clock == GPU else data["gpu_ms"]) is not None:
        raise ValueError("Ambiguous or unknown clock")
    software = data["software_renderer_detected"] or SOFTWARE.search(data["renderer"])
    if require_device_timer and (clock != GPU or software or not renderer_identified(data["renderer"])):
        raise ValueError("Requires a device timer and an identified renderer without known software markers")
    if (data["lighting"] != "direct" or data["environment"] or data["taa"] or
            data["framebuffer"] != "RGBA8" or data["resolution"] != [960, 540]):
        raise ValueError("Unexpected render pass")
    path = data["camera_yaw_pitch_radians"]
    pairs = data["pairs"]
    if (len(path) != 24 or len(pairs) != 24 or data["warmup_pairs"] != 4 or
            not 0 <= data["discarded_pairs"] <= 4):
        raise ValueError("Wrong sample count")
    for i, (pose, pair) in enumerate(zip(path, pairs)):
        t = i / 23
        if len(pose) != 2 or not all(type(x) in (int, float) and isfinite(x) for x in pose):
            raise ValueError(f"Invalid camera pose {i}")
        if (not isclose(pose[0], path[0][0]+.32*t, abs_tol=1e-9) or
                not isclose(pose[1], path[0][1]+.045*sin(pi*t), abs_tol=1e-9)):
            raise ValueError(f"Unexpected camera pose {i}")
        if pair["left_first"] is not (i % 2 == 0) or len(pair["ms"]) != 2:
            raise ValueError(f"Invalid pairing {i}")
        if not all(type(v) in (float, int) and isfinite(v) and v > 0 for v in pair["ms"]):
            raise ValueError(f"Invalid timing {i}")
    stats = data["gpu_ms"] if clock == GPU else data["sync_ms"]
    if len(stats) != 2:
        raise ValueError("Missing comparison")
    for i, side in enumerate(stats):
        times = sorted(pair["ms"][i] for pair in pairs)
        if not isclose(side["median_ms"], median(times)) or not isclose(side["p95_ms"], times[22]):
            raise ValueError("Reported and measured statistics disagree")
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--require-device-timer", action="store_true",
                        help="Reject CPU synchronization, hidden device names and known software renderers")
    args = parser.parse_args()
    try:
        data = json.loads(args.report.read_text(encoding="utf-8"))
        stats = validate(data, args.require_device_timer)
    except (KeyError, ValueError, TypeError, IndexError, OSError) as e:
        parser.error(str(e))
    print(data["renderer"])
    print(data["clock"], "24 direct-light pairs", data["mesh"], "AF", data["anisotropy"])
    for side, summary in zip(("left", "right"), stats):
        print(f"{side:<5} {data[side]:<14} median {summary['median_ms']:.3f} ms   P95 {summary['p95_ms']:.3f} ms")


if __name__ == "__main__":
    main()
