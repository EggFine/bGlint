"""Linux CPU and process memory smoke test on repeated procedural tiles."""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def run(tool, size, method, folder):
    dest = folder / "result.ktx2"
    options = ["--method", method] if method != "one" else ["--method", "auto", "--max-layers", "1"]
    args = [tool, folder / "normal.png", folder / "roughness.png", *options,
            "--threads", "4", "--json", "-o", dest]
    with (folder / "timing.json").open("w+b") as report:
        started = time.perf_counter()
        with subprocess.Popen(args, stdout=report) as proc:
            _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
            if proc.returncode:
                raise subprocess.CalledProcessError(proc.returncode, proc.args)
        wall = time.perf_counter()-started
        report.seek(0)
        info = json.load(report)
    dest.unlink()
    return (size, method, info.get("assessment", {}).get("selected", method),
            info["bake_ms"], round(wall*1000, 2), usage.ru_maxrss, info["bytes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        parser.error("This measurement expects Linux wait4 with ru_maxrss in KiB")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("size", "method", "selected", "bake_ms", "wall_ms", "peak_kib", "bytes"))
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        for size in (1024, 4096):
            for filename in ("normal.png", "roughness.png"):
                with Image.open(ROOT / "examples" / filename) as tile:
                    image = Image.new(tile.mode, (size, size))
                    for y in range(0, size, tile.height):
                        for x in range(0, size, tile.width):
                            image.paste(tile, (x, y))
                    image.save(folder / filename, compress_level=1)
                    image.close()
            for method in ("fit", "refine", "joint", "one", "auto"):
                writer.writerow(run(args.cli.resolve(), size, method, folder))
                sys.stdout.flush()
