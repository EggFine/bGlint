"""Bake the frozen 2.2 cohort and record the paired paths without rerouting between frames."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from urllib.request import urlopen
from directional import TRACKS, manifest
from radial import archive, FIELDS, load_pair

FILES = manifest("validation21.txt")
NAMES = [f[:-11] for f in FILES if f.endswith("_nor_gl.png")]
PATHS = (
    *TRACKS,
    ("sphere", 1, 32),
    ("sphere", 4, -148),
    ("plane", 4, -90),
    ("plane", 4, None),
)


def bake(n):
    folder = args.bakes / n
    folder.mkdir(parents=True)
    sources = []
    for suffix in ("_nor_gl.png", "_Rough.png"):
        p = args.materials / (n + suffix)
        digest, url = FILES[p.name]
        if not p.exists() and args.download:
            data = urlopen(url, timeout=60).read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(url)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            raise ValueError(p)
        sources.append(p)
    for mode, flags in (
        ("guarded", ["--guard-study"]),
        ("radial", []),
        ("auto", ["--max-layers", "1"]),
    ):
        out = folder / (mode + ".ktx2")
        raw = subprocess.check_output(
            [
                args.cli.resolve(),
                *sources,
                "--threads",
                "1",
                "--method",
                mode,
                *flags,
                "--json",
                "-o",
                out,
            ]
        )
        if shutil.which("ktx"):
            subprocess.run(["ktx", "validate", "--warnings-as-errors", out], check=True)
        (folder / (mode + ".json")).write_bytes(raw)
    d = json.loads((folder / "guarded.json").read_bytes())
    a, s = d["inspection"], d["study"]
    expected = "radial" if a["use_radial"] else "auto"
    if (folder / "guarded.ktx2").read_bytes() != (
        folder / (expected + ".ktx2")
    ).read_bytes():
        raise ValueError(n)
    print(n, "baked", flush=True)
    return [
        n,
        a["use_radial"],
        a["risky"],
        a["legacy_risky"],
        not a["agreement"],
        *(
            s[k]
            for k in (
                "fixed",
                "supplemental",
                "count",
                "risks",
                "gain",
                "stability",
                "inspect_ms",
                "extra_ms",
            )
        ),
    ]


def failures():
    root = Path(__file__).resolve().parents[1] / "docs/v22"
    with (root / "choices.csv").open() as f:
        trial = {
            r["material"] for r in csv.DictReader(f) if r["supplemental"] == "True"
        }
    with (root / "paths.csv").open() as f:
        return {
            (
                r["material"],
                r["mesh"],
                int(r["af"]),
                None if r["light"] == "reverse" else int(r["light"]),
            )
            for r in csv.DictReader(f)
            if r["material"] in trial
            and any(
                float(r["test_" + k]) > 1.01 * float(r["auto_" + k])
                for k in ("log", "delta")
            )
        }


def measure(page, n, writer):
    peak = load_pair(page, args.bakes / n, "radial")
    for mesh, af, angle in PATHS:
        if args.recheck and (n, mesh, af, angle) not in args.failures:
            continue
        samples = args.recheck or 64
        repeat = 8 if angle == -90 else 2
        page.evaluate(
            """([cfg,reverse])=>{
            for (const [id,value] of Object.entries(cfg)) el(id).value=value;
            el('scMesh').dispatchEvent(new Event('input'));
            el(reverse?'scReverse':'scRun').click();
        }""",
            [
                dict(
                    scMesh=mesh,
                    scAF=af,
                    scLight=angle or 32,
                    scChoice="radial",
                    scSamples=samples,
                    scRepeat=repeat,
                ),
                angle is None,
            ],
        )
        page.wait_for_function("!el('scMesh').disabled", timeout=120000)
        d = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
        if (
            d["left"],
            d["right"],
            d["mesh"],
            d["anisotropy"],
            d["light_degrees"],
            d["repeat"],
            d["samples_per_pixel"],
            d["path"],
            len(d["frames"]),
            d["texture_size"],
        ) != (
            peak,
            "radial",
            mesh,
            af,
            angle,
            repeat,
            samples,
            "reverse" if angle is None else "camera",
            12,
            [1024, 1024],
        ):
            raise ValueError(n)
        if angle is None:
            assert [f["light_degrees"] for f in d["frames"]][::11] == [-148, 32]
        if args.recheck:
            page.locator("#scMotion").click()
            i = int(page.locator("#scFrame").input_value())
            assert (
                i >= 2
                and page.locator("#scMotion").get_attribute("aria-pressed") == "true"
            )
            d["motion_heatmap_frame"] = i
            stem = f"{n}-{mesh}-af{af}-light{angle}"
            raw = page.locator("#scMap").evaluate("e=>e.toDataURL().split(',')[1]")
            (args.output / "frames" / (stem + "-motion.png")).write_bytes(
                base64.b64decode(raw)
            )
            page.locator("#scMotion").click()
        archive(page, args.output / "frames", n, d)
        writer.writerow(
            [
                n,
                mesh,
                af,
                angle if angle is not None else "reverse",
                samples,
                peak,
                *d["log_rmse"],
                *d["delta_log_rmse"],
            ]
        )
    page.evaluate("el('scene').close()")
    page.wait_for_function("!el('scExport').getAttribute('href')")
    print(n, "measured", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bakes", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--materials", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--html", type=Path)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument(
        "--recheck",
        type=int,
        choices=(64, 256),
        help="Only the nine published failures, with motion maps",
    )
    args = parser.parse_args()
    if args.recheck:
        args.failures = failures()
        if len(args.failures) != 9 or not args.html or args.cli:
            parser.error("Use a complete published study and existing bakes")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.cli:
        with (
            ThreadPoolExecutor(3) as pool,
            (args.output / "choices.csv").open("x", newline="") as f,
        ):
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(
                "material guarded risks legacy split fixed supplemental count extra_risks gain stability inspect_ms extra_ms".split()
            )
            writer.writerows(pool.map(bake, NAMES))
    if args.html:
        from playwright.sync_api import sync_playwright

        (args.output / "frames").mkdir()
        with (
            sync_playwright() as pw,
            (args.output / "paths.csv").open("x", newline="", buffering=1) as f,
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
            for n in NAMES:
                if not args.recheck or any(n == r[0] for r in args.failures):
                    measure(page, n, writer)
            browser.close()
