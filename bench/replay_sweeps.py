"""Run from the 2.4 source tree. Arguments are the bakes folder, Studio HTML and a new output directory."""

import csv, json, os, shutil, sys, hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from radial import load_pair
from playwright.sync_api import sync_playwright

bakes, html, out = map(Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=False)
rows = list(csv.DictReader(open("docs/v22/choices.csv")))
assert len(rows) == 12
with (
    sync_playwright() as pw,
    (out / "sweeps.csv").open("x", newline="", buffering=1) as f,
):
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        "material peak guarded supplemental af sweep single_log radial_log single_delta radial_delta highlight_regression_pct temporal_regression_pct".split()
    )
    browser = pw.chromium.launch(
        executable_path=shutil.which("chromium"),
        args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
    )
    page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1200})
    page.set_content(html.read_text(encoding="utf8"))
    page.locator("#one").click()
    print(
        "Browser",
        browser.version,
        "Studio SHA256",
        hashlib.sha256(html.read_bytes()).hexdigest(),
        flush=True,
    )
    for row in rows:
        name = row["material"]
        peak = load_pair(page, bakes / name, "radial")
        for af in (4, 1):
            for mode in ("reverse", "forward"):
                page.evaluate(
                    """([af,mode])=>{
                    for(const [id,value] of Object.entries({scMesh:'plane',scAF:af,scLight:32,scChoice:'radial',scSamples:64,scRepeat:2}))el(id).value=value;
                    el('scMesh').dispatchEvent(new Event('input'));
                    el(mode==='reverse'?'scReverse':'scSweep').click();
                }""",
                    [af, mode],
                )
                page.wait_for_function("!el('scMesh').disabled", timeout=120000)
                d = page.evaluate(
                    "async()=>await (await fetch(el('scExport').href)).json()"
                )
                angles = [r["light_degrees"] for r in d["frames"]]
                assert (
                    d["path"],
                    d["mesh"],
                    d["anisotropy"],
                    d["samples_per_pixel"],
                    d["repeat"],
                    d["left"],
                    d["right"],
                    d["taa"],
                    d["resolution"],
                    d["texture_size"],
                    len(angles),
                ) == (
                    "light" if mode == "forward" else "reverse",
                    "plane",
                    af,
                    64,
                    2,
                    peak,
                    "radial",
                    False,
                    [192, 108],
                    [1024, 1024],
                    12,
                )
                assert angles[::11] == ([32, -148] if mode == "forward" else [-148, 32])
                assert len(set((x["yaw"], x["pitch"]) for x in d["frames"])) == 1
                for key in (
                    "inputs",
                    "preview",
                    "preview_gpu_ms",
                    "preview_interval_count",
                    "preview_median_interval_ms",
                ):
                    d.pop(key, None)
                (out / f"{name}-{af}-{mode}.json").write_text(
                    json.dumps(d, indent=2) + "\n"
                )
                p, q = d["log_rmse"], d["delta_log_rmse"]
                w.writerow(
                    [
                        name,
                        peak,
                        row["guarded"],
                        row["supplemental"],
                        af,
                        mode,
                        *p,
                        *q,
                        100 * (p[1] / p[0] - 1),
                        100 * (q[1] / q[0] - 1),
                    ]
                )
        page.evaluate("el('scene').close()")
        page.wait_for_function("!el('scExport').getAttribute('href')")
        print(name, "ok", flush=True)
    browser.close()
