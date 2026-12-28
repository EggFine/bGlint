"""Rebake and replay radial, XY and normal-selection controls against the same reference."""
import argparse
import base64
import csv
import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from directional import ROOT, SWEEP, TRACKS, manifest, names

HELD = tuple(n.removesuffix("_nor_gl.png") for n in manifest("validation10.txt") if n.endswith("_nor_gl.png"))
FIELDS = "material mesh af light samples peak auto_log test_log auto_delta test_delta".split()


def bake(args, name):
    folder = args.bakes / name
    folder.mkdir(parents=True)
    paths = []
    files = {**manifest("unseen.txt"), **manifest("angles.txt"), **manifest("validation10.txt")}
    for suffix in ("_nor_gl.png", "_Rough.png"):
        path = args.materials / (name + suffix)
        digest, url = files[path.name]
        if not path.exists() and args.download:
            data = urlopen(url, timeout=60).read()
            if sha256(data).hexdigest() != digest:
                raise ValueError(f"Invalid input from {url}")
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Wrong input {path}")
        paths.append(path)
    for method in (("auto", "radial") if name in HELD else ("auto", "radial", "directional")):
        out = folder / (method + ".ktx2")
        cmd = [args.cli.resolve(), *paths, "--method", method, "--threads", "1", "--json", "-o", out]
        if method == "auto":
            cmd += ["--max-layers", "1"]
        (folder / (method + ".json")).write_bytes(subprocess.check_output(cmd))
        if validator := shutil.which("ktx"):
            subprocess.run([validator, "validate", "--warnings-as-errors", out], check=True)
    print("Baked", name, flush=True)


def tracks(name):
    for mesh, af, angle in (*TRACKS, *SWEEP):
        yield mesh, af, angle, 64
    if name in HELD:
        return
    for file in ("angles", "sweep"):
        with (ROOT / "docs/v09" / (file + ".csv")).open(encoding="utf-8") as source:
            for r in csv.DictReader(source):
                if r["material"] != name:
                    continue
                if r["samples"] == "256" or any(float(r["directional_" + k]) >
                                               1.05 * float(r["auto_" + k]) for k in ("log", "delta")):
                    yield r["mesh"], int(r["af"]), int(r["light"]), 256


def risk_tracks():
    # Freeze membership on the 0.9 64-sample errors, never on the candidate.
    result = set()
    for file in ("angles", "sweep"):
        with (ROOT / "docs/v09" / (file + ".csv")).open(encoding="utf-8") as source:
            for r in csv.DictReader(source):
                if int(r["samples"]) == 64 and any(
                        float(r["directional_"+k]) > 1.05*float(r["auto_"+k]) for k in ("log", "delta")):
                    result.add((r["material"], r["mesh"], int(r["af"]), int(r["light"]), 256))
    assert len(result) == 11
    return result


def archive(page, folder, name, data):
    stem = f"{name}-{data['mesh']}-af{data['anisotropy']}-light{data['light_degrees']}"
    frame = data["risk"]["largest_increase_frame"]
    assert int(page.locator("#scFrame").input_value()) == frame
    raw = page.locator("#scMap").evaluate("e=>e.toDataURL().split(',')[1]")
    (folder / (stem+".png")).write_bytes(base64.b64decode(raw))
    for field in ("inputs", "preview", "preview_interval_count", "preview_median_interval_ms", "preview_gpu_ms"):
        data.pop(field, None)
    data["material"] = name
    data["heatmap_frame"] = frame
    (folder / (stem+".json")).write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")


def load_pair(page, folder, method):
    auto = folder / "auto.json"
    peak = (json.loads(auto.read_bytes())["assessment"]["single"] if auto.exists()
            else json.loads((folder/"guarded.json").read_bytes())["peak_source"])
    page.evaluate("""() => {
        const i = document.createElement('input');
        i.type='file'; i.multiple=true; i.id='loadBakes'; document.body.append(i);
    }""")
    page.locator('#loadBakes').set_input_files([folder / 'auto.ktx2', folder / (method + '.ktx2')])
    page.evaluate("""async ([peak,method])=>{
        const [base,alt]=await Promise.all([...el('loadBakes').files].map(
            async f=>parseKTX(await f.arrayBuffer(),1)));
        el('loadBakes').remove();
        assessment.single=peak; assessment.selected=peak;
        Scene.set(modes.map(m=>m===method?alt:base));
        el('scTAA').checked=false; el('scBase').value='single'; el('openScene').click();
    }""", [peak, method])
    return peak


def run(page, args, name, writer):
    folder = args.bakes / name
    method = 'radial' if args.case == 'radial' else 'directional'
    peak = load_pair(page, folder, method)
    for mesh, af, light, samples in tracks(name):
        if args.risks and (name, mesh, af, light, samples) not in args.risks:
            continue
        page.evaluate("""cfg=>{
            for (const [id,value] of Object.entries(cfg)) el(id).value=value;
            el('scMesh').dispatchEvent(new Event('input'));
            el('scRun').click();
        }""", dict(scMesh=mesh, scAF=af, scLight=light, scChoice=method, scSamples=samples))
        page.wait_for_function("!el('scMesh').disabled", timeout=120000)
        if not page.locator("#scExport").get_attribute("href"):
            raise RuntimeError(page.evaluate("el('sceneAlert').textContent+el('scNote').textContent"))
        t = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
        assert (t['left'], t['right'], t['mesh'], t['anisotropy'], t['light_degrees'],
                t['samples_per_pixel']) == (peak, method, mesh, af, light, samples)
        assert t['texture_size'] == [1024, 1024] and len(t['frames']) == 12
        if args.diagnostics:
            archive(page, args.diagnostics, name, t)
        writer.writerow([name, mesh, af, light, samples, peak, *t['log_rmse'], *t['delta_log_rmse']])
    page.evaluate("el('scene').close()")
    page.wait_for_function("!el('scExport').getAttribute('href')")
    print(name, 'measured', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bakes', type=Path)
    parser.add_argument('--cli', type=Path)
    parser.add_argument('--materials', type=Path)
    parser.add_argument('--download', action='store_true')
    parser.add_argument('--html', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--case', choices=('radial', 'directional', 'controls'), default='radial')
    parser.add_argument('--held', action='store_true')
    parser.add_argument('--diagnostics', type=Path, help="Save per-frame errors and the worst frame heatmap for 11 high-risk tracks or the held-out outlier")
    parser.add_argument('--chromium', default=shutil.which('chromium'))
    args = parser.parse_args()
    if bool(args.cli) != bool(args.materials) or bool(args.out) != bool(args.html) or not (args.cli or args.html):
        parser.error("pass --cli and --materials, or --html and --out, or both pairs")
    if args.held and args.case != "radial":
        parser.error("held-out set is for the frozen radial method only")
    materials = HELD if args.held else names()
    args.risks = None
    if args.diagnostics:
        if not args.html or args.case == 'controls':
            parser.error('diagnostics require a radial or directional Studio replay')
        args.risks = ({("exterior_wall_cladding_03", "plane", 4, 32, 64)}
                      if args.held else risk_tracks())
        materials = sorted({r[0] for r in args.risks})
        args.diagnostics.mkdir(parents=True)
    if args.cli:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda n: bake(args, n), materials))
    if not args.html:
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw, args.out.open("x", newline="", encoding="utf-8", buffering=1) as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS if args.case != 'controls' else
                        FIELDS[:6] + ['xy_log', 'mean_log', 'xy_delta', 'mean_delta'])
        browser = pw.chromium.launch(executable_path=args.chromium, args=['--enable-unsafe-swiftshader'])
        page = browser.new_page(offline=True, viewport={'width': 1420, 'height': 1030})
        html = args.html.read_text(encoding="utf-8")
        if args.case == 'controls':
            # B and C differ only by the source of XY. Both have the same A.
            line = 'float rhs=glintEvaluateDirectional(a,v,l);'
            assert html.count(line) == 1
            html = html.replace(line, 'lhs=glintGGX(glintNormal(base.rg),base.a,v,l,h);\n'
                                      'float rhs=glintGGX(n,a.a,v,l,h);')
        page.set_content(html)
        page.locator('#one').click()
        for name in materials:
            run(page, args, name, writer)
        browser.close()


if __name__ == '__main__':
    main()
