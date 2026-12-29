"""Compare two conventional RGBA8 chains through the research-only Studio entry point."""

import argparse
import json
import sys
import time
from pathlib import Path

from sweep_bakes import materials, verify_pair
from sweep_protocol import DOCS, sha

sys.path.insert(0, str(DOCS.parent / "tools"))
from bglint_verify import protocol, score


def run(a):
    from playwright.sync_api import sync_playwright

    a.output.mkdir(exist_ok=True, parents=True)
    tracks = protocol(json.loads((DOCS / "v26/paths.json").read_bytes()))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=a.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        page.set_content(a.html.read_text(encoding="utf-8"))
        page.locator("#one").click()
        studio = sha(a.html)
        for name in materials():
            manifest = a.trials / (name + ".json")
            deadline = time.monotonic() + a.wait
            while not manifest.is_file() and time.monotonic() < deadline:
                time.sleep(1)
            binding = json.loads(manifest.read_bytes())
            file = a.output / manifest.name
            if file.exists():
                result = json.loads(file.read_bytes())
                if (
                    result["binding"] != binding
                    or result["studio"] != studio
                    or result["browser"] != browser.version
                ):
                    raise ValueError("Mismatched partial experiment")
                continue
            left = a.bakes / name / "auto.ktx2"
            right = a.trials / (name + ".ktx2")
            assert binding["single"] == sha(left) and binding["trial"] == sha(right)
            assert verify_pair(left, right) == binding["changed_mips"]
            peak = json.loads((left.with_suffix(".json")).read_bytes())["assessment"][
                "single"
            ]
            page.evaluate("""() => {
                const i=document.createElement('input');
                i.id="comparison";i.type="file";i.multiple=true;document.body.append(i);
            }""")
            page.locator("#comparison").set_input_files([left, right])
            page.evaluate(
                """async peak=>{
                const [base,candidate]=await Promise.all([...el("comparison").files].map(
                    async f=>parseKTX(await f.arrayBuffer(),1)));
                el("comparison").remove();
                assessment.single=peak;assessment.selected=peak;
                // The slot chooses a conventional sampler. Names in the two
                // slots must be distinct even when the original peak is joint.
                const slot=peak==="joint"?"refine":"joint";
                Scene.set(modes.map(m=>m===slot?candidate:base));
                el("scBase").value="single";el("scChoice").value=slot;
                el("scTAA").checked=false;el("openScene").click();
            }""",
                peak,
            )
            readings = []
            for t in tracks:
                r = page.evaluate("t=>Scene.checkConventional(t)", t)
                assert r["left"] == peak and r["right"] == (
                    "refine" if peak == "joint" else "joint"
                )
                assert (
                    r["compression"] is None
                    and not r.get("diagnosis")
                    and r["peak_source"] is None
                )
                assert (
                    r["texture_size"] == [1024, 1024] and "SwiftShader" in r["renderer"]
                )
                score(r, t)
                for field in list(r):
                    if field.startswith("preview") or field == "inputs":
                        del r[field]
                readings.append(r)
            page.evaluate("el('scene').close()")
            page.wait_for_function("!el('scExport').getAttribute('href')")
            tmp = file.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "binding": binding,
                        "studio": studio,
                        "browser": browser.version,
                        "decoders": ["glintSingle", "glintSingle"],
                        "arms": ["auto-single", "angular"],
                        "paths": readings,
                    },
                    allow_nan=False,
                )
            )
            tmp.replace(file)
            print(name, len(readings), flush=True)
        browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("html", "bakes", "trials", "output"):
        p.add_argument(n, type=Path)
    p.add_argument(
        "--wait", type=int, default=0, help="Seconds to wait for each concurrent bake"
    )
    p.add_argument("--chromium")
    run(p.parse_args())
