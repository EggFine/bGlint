"""Bake actual KTX2s and measure three layouts on the identical Studio camera path."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ("coast_sand_05", "cracked_concrete_wall", "rocks_ground_01")
TRACKS = (("ring", 1, 32), ("bottle", 1, 32), ("plane", 1, 32), ("plane", 4, 32),
          ("plane", 1, -148), ("plane", 4, -148))
SWEEP = tuple(("plane", 4, a) for a in (-90, -50, 105, 135))
FIELDS = ("material", "suite", "mesh", "af", "light", "samples", "peak", "covered", "overlap",
          "vmf_log", "auto_log", "directional_log", "vmf_delta", "auto_delta", "directional_delta")
METHODS = ("vmf", "auto", "directional")


def manifest(file):
    return {name: (digest, url) for name, digest, url in
            (row.split() for row in (ROOT / "bench" / file).read_text().splitlines())}


def names():
    return ORIGINAL + tuple(k.removesuffix("_nor_gl.png") for k in manifest("angles.txt")
                            if k.endswith("_nor_gl.png"))


def bake(args, name):
    folder = args.bakes / name
    folder.mkdir(parents=True)
    files = []
    table = manifest("unseen.txt" if name in ORIGINAL else "angles.txt")
    for suffix in ("_nor_gl.png", "_Rough.png"):
        source = args.materials / (name + suffix)
        digest, url = table[source.name]
        if args.download and not source.exists():
            with urlopen(url, timeout=60) as response:
                raw = response.read()
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"Wrong download {source}")
            source.parent.mkdir(exist_ok=True, parents=True)
            source.write_bytes(raw)
        if sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Wrong input {source}")
        files.append(source)
    for method in METHODS:
        out = folder / (method + ".ktx2")
        cmd = [args.cli.resolve(), *files, "--threads", "1", "--method", method, "--json", "-o", out]
        if method == "auto":
            cmd += ["--max-layers", "1"]
        report = subprocess.check_output(cmd)
        (folder / (method + ".json")).write_bytes(report)
        if validator := shutil.which("ktx"):
            subprocess.run([validator, "validate", "--warnings-as-errors", out], check=True)
    validate(folder)
    print(name, "baked", flush=True)


def validate(folder):
    single = json.loads((folder / "auto.json").read_bytes())["assessment"]["selected"]
    report = json.loads((folder / "directional.json").read_bytes())
    assert report["peak_source"] == single and report["layout"] == "directional-xy-tail-peak-v1"
    buffers = [(folder / (mode + ".ktx2")).read_bytes() for mode in METHODS]
    for i, blob in enumerate(buffers):
        assert struct.unpack_from("<9I", blob, 12) == (37, 1, 1024, 1024, 0, 0, 1, 11, 0)
        assert (b"directional-xy-tail-peak-v1" in blob[:512]) == (i == 2)
    for lod in range(11):
        slices = []
        for blob in buffers:
            offset, length, size = struct.unpack_from("<QQQ", blob, 80 + lod*24)
            assert length == size == 4*(1024 >> lod)**2 and offset+size <= len(blob)
            slices.append(blob[offset:offset+size])
        vmf, auto, variant = slices
        assert variant[0::4] == vmf[0::4] and variant[1::4] == vmf[1::4]
        assert variant[3::4] == auto[3::4]
        if not lod:
            assert vmf == auto and variant[2::4] == variant[3::4]
    return single


def run(page, args, name, writer):
    folder = args.bakes / name
    peak = validate(folder)
    # Bypass only the WASM bake. Use the production KTX2 parser, shader, camera,
    # readback and JSON exporter. The reference always reads a full XYZ normal.
    page.evaluate("""() => {
        const i=document.createElement('input');
        i.type='file'; i.multiple=true; i.id='loadBakes';
        document.body.append(i);
    }""")
    page.locator("#loadBakes").set_input_files([folder / (mode + ".ktx2") for mode in METHODS])
    page.evaluate("""async ({name,peak}) => {
        const [vmf,auto,variant]=await Promise.all([...el('loadBakes').files].map(
            async f=>parseKTX(await f.arrayBuffer(),1)));
        el('loadBakes').remove();
        const chains=modes.map(m=>m==='directional'?variant:m===peak?auto:vmf);
        chains[0]=peak==='fit'?auto:vmf;
        assessment.single=peak;
        assessment.selected=peak;
        names=[name+'_nor_gl.png',name+'_Rough.png'];
        Scene.set(chains);
        el('scTAA').checked=false;
        el('scBase').value='vmf';
        el('openScene').click();
    }""", {"name": name, "peak": peak})
    for mesh, af, light in (SWEEP if args.sweep else TRACKS):
        samples = [64]
        if args.dense and mesh == "plane" and light == 32:
            samples.append(256)
        for count in samples:
            results = []
            for mode in ("auto", "directional"):
                page.evaluate("""cfg=>{
                    for (const [id,value] of Object.entries(cfg)) el(id).value=value;
                    el('scMesh').dispatchEvent(new Event('input'));
                    el('scRun').click();
                }""", {"scMesh": mesh, "scAF": af, "scLight": light, "scChoice": mode,
                       "scSamples": count})
                page.wait_for_function("!el('scMesh').disabled", timeout=120000)
                if not page.locator("#scExport").get_attribute("href"):
                    raise RuntimeError(page.evaluate("el('sceneAlert').textContent+el('scNote').textContent"))
                data = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
                assert data["left"] == "vmf" and data["right"] == (peak if mode == "auto" else mode)
                assert (data["mesh"], data["anisotropy"], data["light_degrees"]) == (mesh, af, light)
                assert data["samples_per_pixel"] == count and len(data["frames"]) == 12
                results.append(data)
            a, b = results
            for key in ("covered", "overlap", "distance", "repeat", "renderer"):
                assert a[key] == b[key], key
            scores = []
            for key in ("log_rmse", "delta_log_rmse"):
                assert a[key][0] == b[key][0], key
                scores += [*a[key], b[key][1]]
            writer.writerow([name, "original" if name in ORIGINAL else "new", mesh, af, light, count,
                             peak, a["covered"], a["overlap"], *("%.9f" % x for x in scores)])
            print(name, mesh, af, light, count, "log", *("%.6f" % x for x in scores[:3]), flush=True)
    page.locator("#scene .close").click()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bakes", type=Path)
    parser.add_argument("--cli", type=Path, help="Bake inputs to a fresh output directory")
    parser.add_argument("--materials", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--html", type=Path, help="Run the browser measurement")
    parser.add_argument("--out", type=Path)
    series = parser.add_mutually_exclusive_group()
    series.add_argument("--dense", action="store_true", help="Repeat the 32 degree plane at 256 samples")
    series.add_argument("--sweep", action="store_true", help="Measure four intermediate light directions")
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    args = parser.parse_args()
    if bool(args.cli) != bool(args.materials) or bool(args.out) != bool(args.html) or not (args.cli or args.html):
        parser.error("pass --cli and --materials, or --html and --out, or both pairs")
    if args.cli:
        with ThreadPoolExecutor(args.jobs) as pool:
            list(pool.map(lambda n: bake(args, n), names()))
    if args.html:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw, args.out.open("x", newline="", encoding="utf-8", buffering=1) as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(FIELDS)
            browser = pw.chromium.launch(executable_path=args.chromium, args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1030})
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.set_content(args.html.read_text(encoding="utf-8"))
            page.locator("#one").click()
            for name in names():
                run(page, args, name, writer)
            print(page.locator("#scDevice").text_content())
            assert not errors, errors
            browser.close()


if __name__ == "__main__":
    main()
