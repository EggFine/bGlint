"""Exercise the optional WebGL2 split view and read back the shipped GLSL."""
import argparse
import csv
from pathlib import Path
import shutil
import sys

from playwright.sync_api import sync_playwright

# Explicit LOD, light and view in degrees. All test materials are 1K.
PROBES = [(0, 0, 0), (.7, 11, 0), (1.5, 26, 0), (2.3, -36, 55), (3.9, 20, -38),
          (6.5, -6, 5), (10, 5, 0)]
MODES = ["fit", "refine", "dual", "joint"]


def test(browser, html, screenshots):
    page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1030})
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_content(html)
    loc = page.locator
    loc("#shader").click()
    assert loc("#glBody").is_visible(), loc("#glError").text_content()
    assert loc("#glMode").input_value() == "vmf"
    page.wait_for_function('el("glDivider").style.left === "50%"')
    loc("#glCheck").click()
    assert float(loc("#glRms").text_content()) < .025, loc("#glError").text_content()
    if screenshots:
        loc("#gpu").screenshot(path=screenshots / "shader.png")
    loc("#glSplit").press("ArrowRight")
    assert loc("#glDivider").evaluate("node => node.style.left") == "51%"
    loc("#glMode").select_option("joint")
    assert loc("#glRms").text_content() == "—"
    loc("#glLod").press("ArrowLeft")
    loc("#glOffset").press("ArrowRight")
    loc("#glAngle").press("ArrowRight")
    loc("#glView").press("ArrowRight")
    loc("#glCheck").click()
    assert float(loc("#glMax").text_content()) < .25, loc("#glError").text_content()
    page.set_viewport_size({"width": 320, "height": 820})
    assert loc("#gpu").evaluate("node => node.scrollWidth <= node.clientWidth")
    loc("#gpu .close").click()
    page.set_viewport_size({"width": 1420, "height": 1030})
    loc("#shader").click()
    loc("#glMode").select_option("refine")
    loc("#glCheck").click()
    assert float(loc("#glRms").text_content()) < .025, loc("#glError").text_content()
    assert not errors, errors
    page.close()

    # Unavailable WebGL must leave the CPU preview and exports operational.
    page = browser.new_page(offline=True)
    page.evaluate("""()=>{
        const context = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function(name,...args) {
            return name === 'webgl2' ? null : context.call(this,name,...args);
        };
    }""")
    page.set_content(html)
    page.locator("#shader").click()
    assert "WebGL 2" in page.locator("#glError").text_content()
    page.locator("#gpu .close").click()
    assert page.locator("#recommended").get_attribute("href").startswith("blob:")
    page.locator("#bake").click()
    page.wait_for_function("el('status').textContent.includes('已完成')")
    assert page.locator("#save3").get_attribute("href").startswith("blob:")
    page.close()


def score(browser, html, root):
    # Use the unmodified KTX2 bytes produced by quality.py. Keep these
    # fixtures out of Studio and out of the network. Reuse one GL context.
    page = browser.new_page(offline=True)
    page.set_content(html)
    page.locator("#shader").click()
    page.evaluate("""() => {
        el('glMode').add(new Option('fit','fit'));
        const input=document.createElement("input");
        input.id="files"; input.type="file"; input.multiple=true;
        document.body.append(input);
    }""")
    with (root/"choices.csv").open(newline="") as file:
        names = [row["material"] for row in csv.DictReader(file) if row["method"] == "fit"]
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("material", "method", "lod", "light", "view", "samples", "rms", "max_abs"))
    for name in names:
        paths = [root/name/(mode+".ktx2") for mode in MODES]
        page.locator("#files").set_input_files(paths)
        rows = page.evaluate("""async ([probes,choices]) => {
            const files = Array.from(el("files").files);
            const maps=await Promise.all(files.map(async (file,i)=>
                parseKTX(await file.arrayBuffer(),choices[i]==="dual"?2:1)));
            if(maps.some(m=>m.length!==11 || m[0].w!==1024 || m[0].h!==1024))
                throw new Error("Expected 1K chains");
            ShaderView.set(maps);
            el("glLod").max=10;
            const rows=[];
            for(const mode of choices){
                el("glMode").value=mode;
                for(const [lod,light,view] of probes){
                    el("glLod").value=lod;
                    el("glView").value=view;
                    el("glAngle").value=light;
                    const stats=ShaderView.verify();
                    if(!stats) throw new Error(el("glError").textContent);
                    rows.push([mode,lod,light,view,1024,stats.rms,stats.worst]);
                }
            }
            return rows;
        }""", [PROBES, MODES])
        for row in rows:
            out.writerow([name, *row[:-2], *(format(v, ".9g") for v in row[-2:])])
        sys.stdout.flush()
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--bakes", type=Path, help="Measure a quality.py directory, print CSV")
    parser.add_argument("--dot-control", action="store_true",
                        help="Use the old 1 - dot^2 denominator for the readback control")
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    text = args.html.read_text(encoding="utf-8")
    if args.dot_control:
        line = "float d = dot(axis, axis) + nh*nh*a2;"
        if text.count(line) != 1:
            parser.error("Expected one copy of the current GLSL denominator")
        text = text.replace(line, "float d = (1.0 - nh*nh) + nh*nh*a2;")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium, args=["--enable-unsafe-swiftshader"])
        test(browser, text, args.screenshots)
        if args.bakes:
            score(browser, text, args.bakes.resolve())
        browser.close()
