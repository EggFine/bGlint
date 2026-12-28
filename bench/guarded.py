"""Bake 27 pinned materials and measure the unseen set in the offline renderer."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen

from directional import names, manifest
from radial import HELD, FIELDS, run

fresh = tuple(
    x.removesuffix("_nor_gl.png")
    for x in manifest("validation20.txt")
    if x.endswith("_nor_gl.png")
)
inputs = {
    k: v
    for file in ["unseen.txt", "angles.txt", "validation10.txt", "validation20.txt"]
    for k, v in manifest(file).items()
}


def bake(name):
    paths = []
    folder = args.bakes / name
    folder.mkdir(parents=True, exist_ok=True)
    for suffix in ["_nor_gl.png", "_Rough.png"]:
        path = args.materials / (name + suffix)
        digest, url = inputs[path.name]
        if args.download and not path.exists():
            data = urlopen(url, timeout=60).read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(url)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        paths.append(path)
    for mode in ("guarded", "radial", "auto") if name in fresh else ("guarded",):
        out = folder / (mode + ".ktx2")
        cmd = [
            args.cli.resolve(),
            *paths,
            "--threads",
            "1",
            "--method",
            mode,
            "--json",
            "-o",
            out,
        ]
        if mode == "auto":
            cmd += ["--max-layers", "1"]
        raw = subprocess.check_output(cmd)
        (folder / (mode + ".json")).write_bytes(raw)
        if validator := shutil.which("ktx"):
            subprocess.run(
                [validator, "validate", "--warnings-as-errors", out], check=True
            )
    data = json.loads((folder / "guarded.json").read_bytes())
    audit = data["inspection"]
    mode = "radial" if audit["use_radial"] else "auto"
    if name in fresh:
        assert (folder / "guarded.ktx2").read_bytes() == (
            folder / (mode + ".ktx2")
        ).read_bytes()
    print(name, mode, flush=True)
    return [
        name,
        mode,
        audit["risky"],
        audit["legacy_risky"],
        *audit["highlight"],
        *audit["motion"],
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bakes", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--materials", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--html", type=Path)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.cli:
        if not args.materials:
            parser.error("Specify --materials when baking")
        with (
            ThreadPoolExecutor(args.jobs) as pool,
            (args.output / "choices.csv").open("x", newline="") as f,
        ):
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(
                "material choice risky legacy single_log radial_log single_delta radial_delta".split()
            )
            writer.writerows(pool.map(bake, (*fresh, *HELD, *names())))
    if args.html:
        from playwright.sync_api import sync_playwright

        args.case, args.risks, args.diagnostics = "radial", None, None
        with (
            sync_playwright() as pw,
            (args.output / "fresh.csv").open("x", newline="", buffering=1) as f,
        ):
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(FIELDS)
            browser = pw.chromium.launch(
                executable_path=args.chromium, args=["--enable-unsafe-swiftshader"]
            )
            page = browser.new_page(
                offline=True, viewport={"width": 1420, "height": 1200}
            )
            page.set_content(args.html.read_text(encoding="utf-8"))
            page.locator("#one").click()
            for n in fresh:
                run(page, args, n, writer)
            browser.close()
