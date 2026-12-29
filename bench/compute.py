"""Generate a repeatable procedural test tile with fine grooves and wavy bands."""

import math
from pathlib import Path
import struct
import zlib

import argparse
import csv
import json
import subprocess
import time
from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("vk", type=Path, nargs="?")
parser.add_argument("output", type=Path)
parser.add_argument("--cpu", type=Path, help="also run matched CPU box and vMF")
parser.add_argument("--device", type=int, help="Vulkan device index")
parser.add_argument(
    "--discard-after-validation",
    action="store_true",
    help="Keep the cost rows and PNG inputs only, deleting each new KTX after validation",
)
parser.add_argument(
    "--inputs-only",
    action="store_true",
    help="Create the PNG workloads without running any bake",
)
args = parser.parse_args()
if not args.inputs_only and args.vk is None:
    parser.error("Specify the Vulkan CLI or choose --inputs-only")
out = args.output
out.mkdir(parents=True)
N = 1024


def chunk(name, data):
    return (
        struct.pack(">I", len(data))
        + name
        + data
        + struct.pack(">I", zlib.crc32(name + data))
    )


def write(name, channels, pixels):
    mode = {1: 0, 3: 2}[channels]
    rows = b"".join(
        b"\0" + pixels[i : i + channels * N]
        for i in range(0, len(pixels), channels * N)
    )
    content = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", N, N, 8, mode, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )
    (out / name).write_bytes(content)


normals, roughness = bytearray(), bytearray()
for y in range(N):
    for x in range(N):
        u, v = math.tau * x / N, math.tau * y / N
        phase = 26 * u + 3 * math.sin(4 * v)
        dx = 0.21 * math.cos(phase) + 0.12 * math.cos(9 * u - 23 * v)
        dy = 0.21 * math.cos(phase) * 12 / 26 * math.cos(
            4 * v
        ) - 0.12 * 23 / 9 * math.cos(9 * u - 23 * v)
        inv = 1 / math.sqrt(1 + dx * dx + dy * dy)
        normals.extend(round(127.5 * (1 + c * inv)) for c in (-dx, -dy, 1))
        roughness.append(round(255 * (0.37 + 0.18 * math.cos(3 * u + 2 * v))))
write("normal.png", 3, normals)
write("roughness.png", 1, roughness)


for size in (4096, 8192):
    for image in ("normal", "roughness"):
        dest = out / f"{size}-{image}.png"
        if dest.exists():
            continue
        with Image.open(out / (image + ".png")) as original:
            bitmap = Image.new(original.mode, (size, size))
            for i in range(0, size, 1024):
                for j in range(0, size, 1024):
                    bitmap.paste(original, (i, j))
            bitmap.save(dest, compress_level=2)
            del bitmap


if args.inputs_only:
    raise SystemExit(0)


def run(cmd):
    import psutil

    start = time.monotonic()
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as p:
        obj = psutil.Process(p.pid)
        peak = 0
        while p.poll() is None:
            try:
                peak = max(peak, obj.memory_info().rss // 1024)
            except psutil.NoSuchProcess:
                pass
            time.sleep(0.01)
        if p.returncode:
            raise subprocess.CalledProcessError(p.returncode, cmd)
        report = json.loads(p.stdout.read())
    return report, round(time.monotonic() - start, 3), peak


with (out / "vk.csv").open("x", newline="", buffering=1) as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        "backend method size levels device software driver host_bake_ms dispatch_ms wait_ms submissions elapsed_s peak_rss_kib storage_bytes device_local_bytes bytes".split()
    )
    for size in (4096, 8192):
        paths = [out / f"{size}-{kind}.png" for kind in ("normal", "roughness")]
        for mode in ("box", "vmf", "hierarchical"):
            for backend in (
                ["cpu", "vulkan"] if args.cpu and mode != "hierarchical" else ["vulkan"]
            ):
                target = out / f"{size}-{backend}-{mode}.ktx2"
                if backend == "cpu":
                    cmd = [
                        args.cpu.resolve(),
                        *paths,
                        "-o",
                        target,
                        "--method",
                        mode,
                        "--threads",
                        "4",
                        "--json",
                    ]
                else:
                    cmd = [args.vk.resolve(), *paths, target, mode]
                    if args.device is not None:
                        cmd.append(str(args.device))
                r, delta, peak = run(cmd)
                assert (r["width"], r["height"], r["levels"], r["method"]) == (
                    size,
                    size,
                    size.bit_length(),
                    mode,
                )
                subprocess.run(
                    ["ktx", "validate", "--warnings-as-errors", target], check=True
                )
                writer.writerow(
                    [
                        backend,
                        mode,
                        size,
                        r["levels"],
                        r.get("name", "4 CPU threads"),
                        r.get("software", ""),
                        r.get("driver", ""),
                        r.get("host_bake_ms", r.get("bake_ms")),
                        r.get("dispatch_ms"),
                        r.get("wait_ms"),
                        r.get("submissions"),
                        delta,
                        peak,
                        r.get("storage_bytes"),
                        r.get("device_local_bytes"),
                        target.stat().st_size,
                    ]
                )
                if args.discard_after_validation:
                    target.unlink()
                print(size, backend, mode, delta, flush=True)
