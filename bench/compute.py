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
import psutil
from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("vk", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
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

with (out / "vk.csv").open("w", newline="", buffering=1) as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        "method size levels device software driver host_bake_ms elapsed_s peak_rss_kib bytes".split()
    )
    for mode in ("vmf", "hierarchical"):
        for size in (4096, 8192):
            target = out / f"{size}-{mode}.ktx2"
            if target.exists():
                target.unlink()
            cmd = [
                args.vk.resolve(),
                out / f"{size}-normal.png",
                out / f"{size}-roughness.png",
                target,
                mode,
            ]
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
                r = json.loads(p.stdout.read())
                assert (
                    p.returncode == 0
                    and r["width"] == size
                    and r["levels"] == size.bit_length()
                )
            delta = time.monotonic() - start
            subprocess.run(
                ["ktx", "validate", "--warnings-as-errors", target], check=True
            )
            writer.writerow(
                [
                    mode,
                    size,
                    r["levels"],
                    r["name"],
                    r["software"],
                    r["driver"],
                    r["host_bake_ms"],
                    round(delta, 2),
                    peak,
                    target.stat().st_size,
                ]
            )
            print(size, mode, delta, flush=True)
