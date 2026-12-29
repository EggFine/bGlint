"""Optional offline browser test. Requires Playwright and a Chromium executable."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from results import load, summary


def test(page, html, native, folder, screenshots, url=None):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    if url:
        page.goto(url)
        page.context.set_offline(True)
    else:
        page.set_content(html.read_text(encoding="utf-8"))
    loc = page.locator
    status = loc("#status")
    assert page.title().startswith("bGlint ")
    assert loc(".brand").text_content().startswith("bGlint")
    assert "bGlint" in loc("footer").text_content()

    def wait():
        page.wait_for_function("!document.getElementById('bake').classList.contains('busy')",
                               timeout=30000)

    def successful():
        wait()
        assert "9 种方案已完成" in status.text_content(), status.text_content()

    def save(element, name):
        with page.expect_download(timeout=6000) as received:
            loc("#"+element).click()
        path = folder / name
        received.value.save_as(path)
        if path.suffix == ".ktx2" and (validator := shutil.which("ktx")):
            subprocess.run([validator, "validate", "--warnings-as-errors", path], check=True)
        return path

    assert float(loc("#score2").text_content()) < float(loc("#score0").text_content()) * .1
    # At high LOD a regular sampling grid would hit only even columns
    # of the alternating groove preset and erase one of the two peaks.
    for width, height in [(256, 256), (8192, 1), (1, 8192)]:
        count, mass, even = page.evaluate("""([w,h]) => {
            const {cells} = footprint({w,h}, {w:1,h:1}, 0, 0);
            return [cells.length, cells.reduce((s, [k,a]) => s+a, 0),
                    cells.reduce((s, [k,a]) => s+(k%2 === 0 ? a : 0), 0)]
        }""", [width, height])
        assert count <= 4096 and abs(1-mass) < 1e-10 and abs(even-.5) < .02
    assert loc("#choice").text_content() == "vMF"
    assert loc("#stats tr").count() == 6
    # A half-texel seam is an equal blend of the first and last codes.
    value = page.evaluate("""() => {
        const layer = {w:2,h:1,count:1,pixels:[255,0,0,40, 0,255,0,120]};
        const pixel=[0,0,0,0];
        bilinear(layer,0,.5,1,pixel);
        return pixel;
    }""")
    assert value == [127.5, 127.5, 0, 80]
    for w in (320, 390, 960, 1420):
        page.set_viewport_size({"width": w, "height": 1030})
        assert page.evaluate("document.documentElement.scrollWidth") <= w
        if screenshots:
            page.screenshot(path=screenshots / f"studio-{w}.png", full_page=True)
    choices, tracks = load(ROOT / "docs/v05")
    _, before = load(ROOT / "docs")
    fresh = {k: v for k, v in tracks.items() if choices[k[0], "fit"]["suite"] == "blind"}

    def scores(rows, mode="auto", metric=0):
        _, gain, _, win, loss, worst, _ = summary(rows, mode, metric)
        assert loc("#improvement").text_content() == f"{gain:+.2f}%"
        assert loc("#wins").text_content() == f"{win} / {len(rows)-win-loss} / {loss}"
        if not loc("#group").is_checked():
            assert loc("#records tr").count() == len(rows)
            assert loc("#records tr .orange").count() == loss
            assert worst[0] in loc("#records tr").first.text_content()

    loc("#validation").click()
    study = page.frame_locator("#studyFrame")
    study.locator("#holdSummary tr").first.wait_for()
    assert study.locator("#heldRows tr").count() == 12
    with page.expect_download() as saved:
        study.locator("#heldRows a").first.click()
    assert len(json.loads(Path(saved.value.path()).read_bytes())["tracks"]) == 1
    if screenshots:
        loc("#study").screenshot(path=screenshots / "holdout.png")
    study.locator("[data-view=history]").click()
    study.locator("#trace circle").first.wait_for()
    assert study.locator("#summary tr").count() == 4
    assert "10 → 11" in study.locator("#pair").text_content()
    if screenshots:
        loc("#study").screenshot(path=screenshots / "motion.png")
    loc("#studyArchive").click()
    study.locator("#summary strong").first.wait_for()
    assert study.locator("tbody tr").count() == 120
    assert study.locator("#summary strong").first.text_content() == "+6.264%"
    assert study.locator("#summary strong").last.text_content() == "9 / 12"
    study.locator("#metric").select_option(index=1)
    assert study.locator("#summary strong").nth(1).text_content() == "-30.282%"
    if screenshots:
        loc("#study").screenshot(path=screenshots / "blind.png")
    study.locator("#candidate").select_option("baseline")
    assert study.locator("#summary strong").first.text_content() == "+1.031%"
    study.locator("#metric").select_option(index=0)
    study.locator("nav button").first.click()
    assert study.locator("tbody tr").count() == 80
    assert study.locator("#summary strong").first.text_content() == "+2.763%"
    study.locator("#suite").select_option("1")
    assert study.locator("#summary strong").nth(1).text_content() == "-0.042%"
    study.locator("#route").select_option("radial")
    assert study.locator("#summary strong").nth(1).text_content() == "-14.582%"
    study.locator("#route").select_option("guarded")
    study.locator("#suite").select_option("-1")
    assert study.locator("tbody tr").count() == 226
    if screenshots:
        loc("#study").screenshot(path=screenshots / "validation.png")
    study.locator("nav button").nth(1).click()
    assert study.locator("#summary strong").last.text_content() == "4 / 8"
    study.locator("nav button").nth(2).click()
    assert study.locator("#summary strong").last.text_content() == "3 / 12"
    loc("#study .close").click()
    loc("#results").click()
    scores(tracks)
    if screenshots:
        loc("#evidence").screenshot(path=screenshots / "results.png")
    loc("#sortGain").click()
    assert loc("#records tr").first.locator(".lime").count() == 1
    loc("#sortGain").click()
    assert loc("#records tr").first.locator(".orange").count() == 1
    loc("#baseline").select_option("old_auto")
    assert loc("#scope").is_disabled() and loc("#scope").input_value() == "old"
    assert loc("#improvement").text_content() == "+2.60%"
    assert loc("#wins").text_content() == "56 / 54 / 2"
    assert loc("#overhead").text_content() == "0.00%"
    assert "-0.00%" not in loc("#records").text_content()
    if screenshots:
        loc("#evidence").screenshot(path=screenshots / "comparison.png")
    loc("#mode").select_option("one")
    loc("#baseline").select_option("old_one")
    scores({k: {"fit": v["one"], "one": tracks[k]["one"]} for k, v in before.items()}, "one")
    loc("#baseline").select_option("fit")
    loc("#mode").select_option("auto")
    assert loc("#scope").is_enabled()
    loc("#scope").select_option("all")
    loc("#group").check()
    assert loc("#records tr").count() == 40
    loc("#scope").select_option("new")
    scores(fresh)
    assert loc("#records tr").count() == 12
    loc("#mode").select_option("joint")
    scores(fresh, "joint")
    loc("#mode").select_option("dual")
    scores(fresh, "dual")
    loc("#scope").select_option("all")
    loc("#track").select_option("sweep")
    loc("#mode").select_option("refine")
    loc("#metric").select_option("1")
    scores({k: v for k, v in tracks.items() if k[1] == "sweep"}, "refine", 1)
    loc("#evidence .close").click()
    loc("#info").click()
    assert loc("#help").is_visible()
    loc("#help .close").click()
    loc("#error").click()
    assert loc("#error").get_attribute("aria-pressed") == "true"
    loc("#light").click()
    before = loc("#where").text_content()
    loc("#p2").click(position={"x": 12, "y": 20})
    assert before != loc("#where").text_content()
    loc("#lod").press("ArrowRight")
    page.wait_for_function('document.querySelector("#lv").textContent==="LOD 2.1"')
    loc("#angle").press("ArrowRight")
    page.wait_for_function('document.querySelector("#deg").textContent==="1°"')
    loc("#view").press("ArrowRight")
    page.wait_for_function('document.querySelector("#viewDeg").textContent==="1°"')
    assert "三线性" in loc("#split").text_content()
    assert all(float(loc("#score"+str(i)).text_content()) >= 0 for i in range(4))
    loc("#bake").click()
    successful()
    print("Rebaked the default material")
    loc('[data-demo="1"]').click()
    successful()
    assert loc("#title").text_content() == "混合光泽"
    assert loc("#choice").text_content() == "双峰拟合"
    loc("#one").click()
    assert loc("#choice").text_content() == "vMF"
    assert loc("#recommended").get_attribute("href") == loc("#save5").get_attribute("href")
    report = json.loads(save("json", "mix.json").read_bytes())
    assert report["max_layers"] == 1 and report["selected"] == "vmf"
    loc("#both").click()
    assert loc("#recommended").get_attribute("href") == loc("#save2").get_attribute("href")
    loc('[data-demo="2"]').click()
    successful()
    assert loc("#choice").text_content() == "vMF"
    print("Checked all three procedural presets, automatic selection and budget changes")
    # Cancel in the same event loop turn so this works even for a tiny material.
    page.evaluate("()=>{const b=document.querySelector('#bake');b.click();b.click()}")
    assert "已取消" in status.text_content()
    assert all(loc("#"+name).get_attribute("href") is None
               for name in ("save0", "save1", "save2", "save3", "save4", "save5", "recommended", "json"))
    loc('[data-demo="0"]').click()
    n, r = ROOT / "examples/normal.png", ROOT / "examples/roughness.png"
    loc("#file0").set_input_files(n)
    loc("#bake").click()
    wait()
    assert "尺寸不同" in status.text_content(), status.text_content()
    loc("#file1").set_input_files(r)
    loc("#bake").click()
    successful()
    for i, mode in enumerate(("fit", "refine", "dual", "joint", "box", "vmf", "directional", "radial", "ellipse", "auto")):
        web = save("recommended" if mode == "auto" else "save"+str(i), mode+"-browser.ktx2")
        expected = folder / (mode + "-native.ktx2")
        subprocess.run([native.resolve(), n, r, "-o", expected, "--method", mode], check=True)
        assert web.read_bytes() == expected.read_bytes(), f"{mode} output differs"
    report = json.loads(save("json", "sample.json").read_bytes())
    result = json.loads(subprocess.check_output([native.resolve(), n, r, "-o", folder/"check.ktx2",
                                                "--method", "auto", "--json"]))
    assert report["assessment"]["radial_audit"]["directions"] == 16
    assert loc("#radialAudit").text_content()
    assert result["assessment"]["selected"] == report["selected"]
    for candidate in ("fit", "refine", "dual", "joint", "box", "vmf"):
        for metric in ("highlight", "motion"):
            assert abs(result["assessment"][candidate][metric] -
                       report["assessment"][candidate][metric]) < 1e-7
    guard = folder / "guarded.ktx2"
    native_info = json.loads(subprocess.check_output([native.resolve(), n, r, "-o", guard,
                                                 "--method", "guarded", "--json"]))["inspection"]
    inspect = report["assessment"]["inspection"]
    assert native_info["use_radial"] == inspect["use_radial"]
    assert native_info["risky"] == inspect["risky"]
    loc("#diagnose").click()
    local = json.loads(save("diagExport","small.json").read_bytes())
    assert set(local) == {"schema","version","radial","risk_count","legacy_count","votes","highlight","motion"}
    assert local["votes"] == [p["accepted"] for p in inspect["passes"]]
    assert local["radial"] == native_info["use_radial"]
    assert loc("#probes button").count() == len(inspect["probes"]) == 96
    loc("#probes button").nth(25).click()
    assert "LOD" in loc("#diagStats").text_content()
    assert save("guardDownload","guarded-browser.ktx2").read_bytes() == guard.read_bytes()
    loc("#compareBC").click()
    page.wait_for_function("document.querySelector('#diagScores').childElementCount === 2",timeout=45000)
    assert "建议" in loc("#diagBudget").text_content()
    if screenshots:
        loc("#diagnosis").screenshot(path=screenshots / "diagnosis.png")
    loc("#diagnosis .close").click()
    print("Verified eleven exports, guarded probes, budget estimates and the JSON report")
    loc("#blocks summary").click()
    for method, layout in (("auto", "bc7"), ("auto", "bc5-bc7"),
                           ("directional", "bc7"), ("radial", "bc5-bc7")):
        loc("#bcMethod").select_option(method)
        tag = method + "-" + layout
        loc("#layout").select_option(layout)
        loc("#compress").click()
        page.wait_for_function("() => document.getElementById('compress').textContent==='重新压缩' || document.getElementById('bcStatus').textContent.includes('失败')", timeout=30000)
        assert "失败" not in loc("#bcStatus").text_content(), loc("#bcStatus").text_content()
        paths = [folder / (tag+"-0.ktx2")]
        extra = []
        if layout == "bc5-bc7":
            paths.append(folder / (tag+"-1.ktx2"))
            extra = ["--roughness-output", paths[1]]
        info = json.loads(subprocess.check_output([native.resolve(), n, r, "--method", method, "--format",
                                                   layout, "--json", "-o", paths[0], *extra]))
        for i, f in enumerate(paths):
            artifact = save(f"bcLinks a:nth-child({i+1})", "web-"+f.name)
            assert artifact.read_bytes() == f.read_bytes()
        bc = json.loads(save("bcLinks a:last-child", tag+".json").read_bytes())
        assert bc["selected"] == info["selected"] and bc["bytes"] == info["bytes"]
        if method != "auto":
            assert bc["angular_method"] == info["angular_method"] == method
            assert bc["optimized_blocks"] == info["optimized_blocks"]
    loc("#bcMethod").select_option("auto")
    loc("#layout").select_option("bc7")
    loc("#bcFeedback").select_option("2")
    loc("#compress").click()
    page.wait_for_function("document.getElementById('bcLinks').childElementCount===2", timeout=45000)
    check_bc = folder / "bc-optimized.ktx2"
    native_bc = json.loads(subprocess.check_output([native.resolve(), n, r, "--method", "auto", "--format",
                        "bc7", "--perceptual", "--json", "-o", check_bc]))
    assert save("bcLinks a:first-child","bc-opt-browser.ktx2").read_bytes() == check_bc.read_bytes()
    audit = json.loads(save("bcLinks a:last-child","bc-opt.json").read_bytes())
    assert native_bc["perceptual"]["applied_blocks"] == audit["perceptual"]["applied_blocks"]
    loc("#compress").click()
    loc("#compress").click()
    assert loc("#bcLinks a").count() == 0
    print("Verified automatic and angular compressed layouts against native blocks")
    loc("#advanced summary").click()
    loc("#minGain").fill("1")
    loc("#flip").check()
    loc("#channel").select_option("1")
    loc("#bake").click()
    successful()
    assert loc("#split").text_content().endswith(" 0.0%")
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--loopback", action="store_true", help="Exercise the optional localhost launcher")
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as temp:
        browser = pw.chromium.launch(executable_path=args.chromium)
        if args.loopback:
            launcher = subprocess.Popen(
                [sys.executable, ROOT / "web/open_studio.py", args.html, "--no-browser"],
                stdout=subprocess.PIPE, text=True)
            try:
                url = launcher.stdout.readline().split()[2]
                assert url.startswith("http://127.0.0.1:")
                test(browser.new_page(), args.html, args.cli, Path(temp), args.screenshots, url)
            finally:
                launcher.terminate()
                launcher.wait()
        else:
            test(browser.new_page(offline=True), args.html, args.cli, Path(temp), args.screenshots)
        browser.close()
