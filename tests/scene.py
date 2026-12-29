"""Offline WebGL 2 integration test and optional mesh benchmark for Studio."""
import argparse
import csv
import hashlib
import json
import math
import shutil
import statistics
from pathlib import Path

from playwright.sync_api import sync_playwright


def wait_preview(page):
    page.wait_for_function("""() => el('sceneAlert').textContent ||
        el('scView').textContent.includes(el('scTAA').checked ? '8/8' : 'TAA off')""")
    assert not page.locator("#sceneAlert").text_content(), page.locator("#sceneAlert").text_content()


def measure(page, samples=64):
    loc = page.locator
    loc("#scRun").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=90000)
    assert loc("#scExport").get_attribute("href"), loc("#scNote").text_content()
    with page.expect_download() as download:
        loc("#scExport").click()
    data = json.loads(download.value.path().read_text(encoding="utf-8"))
    assert data["resolution"] == [192, 108] and data["samples_per_pixel"] == samples
    assert not data["taa"] and len(data["frames"]) == 12
    assert data["covered"] == sum(f["pixels"] for f in data["frames"])
    assert 0 < data["overlap"] < data["covered"] <= 192 * 108 * 12
    assert all(math.isfinite(x) and x >= 0 for x in data["log_rmse"] + data["delta_log_rmse"])
    for i in range(2):
        square_sum = sum(f["pixels"] * f["rmse"][i] ** 2 for f in data["frames"])
        assert math.isclose(math.sqrt(square_sum / data["covered"]), data["log_rmse"][i])
    print(data["mesh"], data["left"], data["right"], data["anisotropy"],
          data["log_rmse"], data["delta_log_rmse"], flush=True)
    assert loc("#scNote").evaluate("e=>e.classList.contains('worse')") == any(
        data[key][1] > data[key][0] for key in ("log_rmse", "delta_log_rmse"))
    return data


def compress(page, layout):
    loc = page.locator
    if not loc("#blocks").evaluate("node => node.open"):
        loc("#blocks summary").click()
    loc("#layout").select_option(layout)
    loc("#compress").click()
    page.wait_for_function("Compression.current || el('bcStatus').textContent.includes('失败')",
                           timeout=180000)
    assert page.evaluate("!!Compression.current"), loc("#bcStatus").text_content()
    loc("#openScene").click()
    assert loc("#scChoice").input_value() == "bc", loc("#sceneAlert").text_content()


def profile(page):
    loc = page.locator
    page.evaluate("() => { el('scTime').click(); el('scTime').click(); }")
    assert "已取消" in loc("#scTimeNote").text_content() and loc("#scRun").is_enabled()
    loc("#scTime").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=120000)
    assert loc("#scTimeExport").get_attribute("href"), loc("#scTimeNote").text_content()
    with page.expect_download() as download:
        loc("#scTimeExport").click()
    data = json.loads(download.value.path().read_text(encoding="utf-8"))
    assert len(data["pairs"]) == len(data["camera_yaw_pitch_radians"]) == 24
    assert data["resolution"] == [960, 540] and not data["taa"] and not data["environment"]
    gpu = data["clock"] == "EXT_disjoint_timer_query_webgl2"
    assert (data["sync_ms"] if gpu else data["gpu_ms"]) is None
    assert data["warmup_pairs"] == 4
    for i, pair in enumerate(data["pairs"]):
        assert pair["left_first"] == (i % 2 == 0)
        assert len(pair["ms"]) == 2 and all(math.isfinite(x) and x > 0 for x in pair["ms"])
    for side, stats in enumerate(data["gpu_ms"] if gpu else data["sync_ms"]):
        values = [pair["ms"][side] for pair in data["pairs"]]
        assert math.isclose(statistics.median(values), stats["median_ms"])
        assert sorted(values)[22] == stats["p95_ms"]
    print(data["clock"], data["left"], data["right"], "validated", flush=True)
    return data


def timer_unit(page):
    # Exercise disjoint retry and cleanup deterministically even on software-only CI.
    # These injected values never enter the browser UI, exports or measured CSVs.
    ok = page.evaluate("""async () => {
        let issued=0, removed=0, disjoint=true, polls=0;
        const gl={
            createQuery:()=>({index:issued++}), deleteQuery:()=>++removed,
            getParameter:()=>{ if (issued===2 && disjoint) { disjoint=false; return true; } return false; },
            getQueryParameter:(q,k)=>k===1 ? ++polls>1 : (q.index+1)*1000000,
            QUERY_RESULT_AVAILABLE:1, QUERY_RESULT:2, NO_ERROR:0, getError:()=>0,
            readPixels:()=>{}, isContextLost:()=>false, beginQuery:()=>{},endQuery:()=>{},flush:()=>{}
        };
        let data=await timeDrawPairs({gl,timer:{},active:()=>true,draw:()=>{},progress:()=>{},
                                      warmup:1,count:2});
        return removed===6 && issued===6 && data.discarded_pairs===1 && data.sync_ms===null &&
               data.pairs[0].ms.join(',')==='3,4' && data.pairs[1].ms.join(',')==='6,5';
    }""")
    assert ok


def smoke(page, screenshots):
    loc = page.locator
    loc("#openScene").click()
    wait_preview(page)
    print(loc("#scDevice").text_content(), flush=True)
    timer_unit(page)
    # Cancel in the same task to avoid a timing-dependent test.
    page.evaluate("() => { el('scRun').click(); el('scRun').click(); }")
    assert "已取消" in loc("#scNote").text_content() and loc("#scMesh").is_enabled()
    original = measure(page)
    assert original["triangles"] == 25600 and original["log_rmse"][0] > 0
    if screenshots:
        wait_preview(page)
        loc("#scene").screenshot(path=screenshots / "scene.png")
    loc("#scEnv").uncheck()
    loc("#scTAA").uncheck()
    wait_preview(page)
    off = measure(page)
    for key in ("covered", "overlap", "log_rmse", "delta_log_rmse"):
        assert off[key] == original[key], key
    loc("#scChoice").select_option("box")
    assert not loc("#scExport").get_attribute("href")
    same = measure(page)
    for key in ("log_rmse", "delta_log_rmse"):
        assert same[key][0] == same[key][1] == original[key][0] > 0
    loc("#scBase").select_option("vmf")
    loc("#scChoice").select_option("directional")
    loc("#scSamples").select_option("256")
    directional = measure(page, 256)
    assert directional["right"] == "directional" and directional["peak_source"]
    timing = profile(page)
    assert timing["left"] == "vmf" and timing["right"] == "directional"
    assert loc("#scExport").get_attribute("href")
    if screenshots:
        wait_preview(page)
        loc("#scene").screenshot(path=screenshots / "directional.png")
    loc("#scSamples").select_option("64")
    loc("#scBase").select_option("box")
    assert not loc("#scTimeExport").get_attribute("href")
    loc("#scMesh").select_option("bottle")
    loc("#scChoice").select_option("dual")
    loc("#scEnv").check()
    loc("#scTAA").check()
    loc("#scTint").select_option("silver")
    loc("#scPlay").click()
    page.wait_for_function("el('scView').textContent.includes('帧间隔')", timeout=60000)
    assert loc("#scPlay").get_attribute("aria-pressed") == "true"
    loc("#scPlay").click()
    timed = measure(page)
    assert 8 <= timed["preview_interval_count"] <= 60 and timed["preview_median_interval_ms"] > 0
    loc("#scReset").click()
    wait_preview(page)
    bottle = measure(page)
    assert bottle["triangles"] == 4510 and bottle["right"] == "dual"
    assert bottle["log_rmse"][0] != bottle["log_rmse"][1]
    if screenshots:
        wait_preview(page)
        loc("#scene").screenshot(path=screenshots / "bottle.png")
    loc("#scMesh").select_option("plane")
    loc("#scAF").select_option("4")
    loc("#scTAA").uncheck()
    loc("#scene .close").click()
    for layout in ("bc7", "bc5-bc7"):
        compress(page, layout)
        wait_preview(page)
        data = measure(page)
        assert data["triangles"] == 2 and data["anisotropy"] == 4
        assert data["compression"]["format"] == layout
        assert data["log_rmse"][0] != data["log_rmse"][1]
        loc("#scene .close").click()
    for method, layout in (("radial","bc5-bc7"),("directional","bc7")):
        loc("#bcMethod").select_option(method)
        compress(page, layout)
        wait_preview(page)
        data = measure(page)
        assert data["compression"]["angular_method"] == method
        assert data["compression"]["final_loss"] <= data["compression"]["initial_loss"]
        loc("#scene .close").click()
    loc("#bcMethod").select_option("auto")
    loc('[data-demo="3"]').click()
    page.wait_for_function("assessment || el('status').classList.contains('problem')", timeout=180000)
    assert loc("#openScene").is_enabled(), loc("#status").text_content()
    loc("#openScene").click()
    loc("#scTAA").check()
    loc("#scGrazing").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=90000)
    assert loc("#scExport").get_attribute("href"), loc("#scNote").text_content()
    data = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
    assert data["texture_size"] == [1024, 1024] and data["mesh"] == "plane"
    assert data["light_degrees"] == 32 and loc("#scDegrees").text_content() == "32°"
    assert (data["anisotropy"], data["samples_per_pixel"]) == (4, 64)
    assert data["left"] == data["peak_source"] == "joint" and data["right"] == "directional"
    assert data["log_rmse"][1] < data["log_rmse"][0], data["log_rmse"]
    if screenshots:
        wait_preview(page)
        loc("#scene").screenshot(path=screenshots / "rocks.png")
    loc("#scSweep").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=120000)
    data = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
    assert data["path"] == "light" and data["right"] == "radial" and data["left"] == "joint"
    assert data["light_degrees"] is None
    assert data["frames"][0]["delta_rmse"] is None
    assert sum(f["overlap"] for f in data["frames"]) == data["overlap"]
    for i in (0, 1):
        total = sum(f["delta_rmse"][i]**2 * f["overlap"] for f in data["frames"] if f["overlap"])
        assert abs((total/data["overlap"])**.5 - data["delta_log_rmse"][i]) < 1e-9
    assert data["frames"][0]["light_degrees"] == 32 and data["frames"][-1]["light_degrees"] == -148
    assert len({f["yaw"] for f in data["frames"]}) == 1
    assert data["risk"]["frames_above_one_percent"] == sum(
        f["rmse"][1] > 1.01*f["rmse"][0] for f in data["frames"])
    assert loc("#scHeat").is_visible()
    assert loc("#scVerdict").is_visible()
    assert loc("#scFallback").get_attribute("href") == loc("#save3").get_attribute("href")
    assert loc("#scRadial").get_attribute("href") == loc("#save7").get_attribute("href")
    with page.expect_download() as shader:
        loc("#scShader").click()
    assert "float glintRadial(" in shader.value.path().read_text(encoding="utf-8")
    loc("#scMotion").click()
    assert int(loc("#scFrame").input_value()) == data["motion"]["worst_pair"]["frame"]
    assert data["diagnosis"]["pair"][1] == data["motion"]["worst_pair"]["frame"]
    loc("#scMotion").click()
    angular=data["diagnosis"]["angular"]
    assert angular["pixels"]*12==data["covered"] and angular["poses"]==12
    assert abs(angular["mean_only_h"]**2+angular["varying_only_h"]**2-
               sum(h*h for h in data["log_rmse"]))<1e-12
    assert loc("#scAngular").is_visible() and loc("#scAngles option").count()==11
    assert int(loc("#scAngles").input_value())==data["motion"]["worst_pair"]["frame"]
    loc("#scAngles").select_option("3")
    loc("#scJumpPair").click()
    assert loc("#scMotion").get_attribute("aria-pressed")=="true"
    assert loc("#scFrame").input_value()=="3" and "2 → 3" in loc("#scDetail").text_content()
    loc("#scMotion").click()
    loc("#scFrame").fill("1")
    first = loc("#scMap").evaluate("e=>e.toDataURL()")
    loc("#scFrame").fill("12")
    assert first != loc("#scMap").evaluate("e=>e.toDataURL()")
    if screenshots:
        loc("#scFrame").fill("1")
        loc("#scene").screenshot(path=screenshots / "heat.png")
    with page.expect_download() as saved:
        loc("#scPath").click()
    project = json.loads(saved.value.path().read_bytes())
    assert project["schema"] == "bglint-motion-1" and len(project["tracks"]) == 1
    loc("#scFile").set_input_files(saved.value.path())
    loc("#scReview").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=120000)
    custom = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
    assert custom["motion"] == data["motion"]
    assert loc("#scMotion").get_attribute("aria-pressed") == "true"
    assert int(loc("#scFrame").input_value()) == custom["motion"]["worst_pair"]["frame"]
    assert custom["diagnosis"]["max_filtered_change"] <= 1e-6
    for factor in (2,4):
        loc("#scDensity").select_option(str(factor))
        loc("#scReview").click()
        page.wait_for_function("!el('scMesh').disabled", timeout=120000)
        dense = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
        assert dense["sampling_factor"]==factor and len(dense["frames"])==1+11*factor
        assert sum(f["overlap"] for f in dense["frames"])==dense["overlap"]==factor*custom["overlap"]
        for a,b in zip(custom["frames"],dense["frames"][::factor],strict=True):
            assert a["rmse"]==b["rmse"] and a["light_degrees"]==b["light_degrees"]
        for f in dense["frames"][1:]:
            e=f["energy"]
            assert math.isclose(e["cross"]+e["squared"],e["difference"],rel_tol=1e-7,abs_tol=1e-10)
        with page.expect_download() as resaved:
            loc("#scPath").click()
        assert json.loads(resaved.value.path().read_bytes())==project
    loc("#scDensity").select_option("1")
    loc("#scReverse").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=120000)
    reverse = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
    for k in ("log_rmse", "delta_log_rmse"):
        for i in (0, 1):
            assert math.isclose(reverse[k][i], data[k][i], abs_tol=1e-10)
    loc("#scJoint").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=120000)
    joint = page.evaluate("async()=>await (await fetch(el('scExport').href)).json()")
    assert joint["path"] == "joint" and joint["frames"][0]["yaw"] != joint["frames"][-1]["yaw"]
    stationary = page.evaluate("""() => Scene.check({name:'static',mesh:'plane',af:1,repeat:2,
        samples:64,frames:Array(12).fill([.54,.36,32])})""")
    assert stationary["delta_log_rmse"] == [0, 0]
    assert stationary["motion"]["temporal"] == {"difference": 0, "relative": None, "above_limit": False}
    assert page.evaluate("r=>{r.log_rmse=[0,1];return Motion.compare(r).status}", stationary)=="exceeded"
    loc("#scLight").fill("-148")
    assert not loc("#scHeat").is_visible()
    assert loc("#scDegrees").text_content() == "-148°" and not loc("#scExport").get_attribute("href")
    loc("#scene .close").click()
    page.set_viewport_size({"width": 320, "height": 820})
    loc("#openScene").click()
    assert loc("#scene").evaluate("node => node.scrollWidth <= node.clientWidth")
    loc("#scene .close").click()


def unavailable(browser, html):
    page = browser.new_page(offline=True)
    page.evaluate("""() => {
        const context = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function(name, ...args) {
            return name === 'webgl2' ? null : context.call(this, name, ...args);
        };
    }""")
    page.set_content(html)
    page.locator("#openScene").click()
    assert "WebGL 2" in page.locator("#sceneAlert").text_content()
    page.locator("#scene .close").click()
    assert page.locator("#recommended").get_attribute("href").startswith("blob:")
    page.close()


def benchmark(page, root, out, screenshots):
    loc = page.locator

    manifest = Path(__file__).resolve().parents[1] / "bench/unseen.txt"
    hashes = {parts[0]: parts[1] for parts in map(str.split, manifest.read_text().splitlines())}

    def take(name, mesh, af, light):
        loc("#scMesh").select_option(mesh)
        loc("#scAF").select_option(str(af))
        loc("#scLight").fill(str(light))
        loc("#scReset").click()
        data = measure(page)
        assert (data["mesh"], data["anisotropy"], data["light_degrees"]) == (mesh, af, light)
        assert data["left"] == "vmf" and data["right"] != "dual"
        comp = data["compression"]
        writer.writerow([name, mesh, af, light, comp["format"] if comp else "rgba8",
                         comp["selected"] if comp else data["right"], data["covered"], data["overlap"],
                         *(f"{x:.9f}" for x in data["log_rmse"] + data["delta_log_rmse"])])
        out.flush()
        return data

    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["material", "mesh", "af", "light", "format", "selected", "covered", "overlap",
                     "vmf_log", "auto_log", "vmf_delta", "auto_delta"])
    loc("#one").click()
    for name in ("coast_sand_05", "cracked_concrete_wall", "rocks_ground_01"):
        print(name, flush=True)
        for i, suffix in enumerate(("_nor_gl.png", "_Rough.png")):
            source = root / (name + suffix)
            if hashlib.sha256(source.read_bytes()).hexdigest() != hashes[source.name]:
                raise ValueError(f"Wrong 1K input {source}")
            loc(f"#file{i}").set_input_files(source)
        loc("#bake").click()
        page.wait_for_function("assessment || el('status').classList.contains('problem')", timeout=180000)
        assert loc("#openScene").is_enabled(), loc("#status").text_content()
        loc("#openScene").click()
        loc("#scTAA").uncheck()
        loc("#scBase").select_option("vmf")
        loc("#scChoice").select_option("auto")
        for mesh, af, light in [("ring", 1, 32), ("bottle", 1, 32),
                                ("plane", 1, 32), ("plane", 4, 32),
                                ("plane", 1, -148), ("plane", 4, -148)]:
            report = take(name, mesh, af, light)
            assert report["compression"] is None
            if screenshots and mesh == "bottle":
                loc("#scTAA").check()
                wait_preview(page)
                loc("#scene").screenshot(path=screenshots / (name + ".png"))
                loc("#scTAA").uncheck()
        loc("#scene .close").click()
        for layout in ("bc7", "bc5-bc7"):
            compress(page, layout)
            for mesh, af, light in [("plane", 4, 32), ("plane", 4, -148), ("bottle", 1, 32)]:
                report = take(name, mesh, af, light)
                assert report["compression"]["format"] == layout
            loc("#scene .close").click()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--materials", type=Path, help="Poly Haven PNGs for the optional benchmark")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    args = parser.parse_args()
    if bool(args.materials) != bool(args.out):
        parser.error("supply --materials and --out together")
    html = args.html.read_text(encoding="utf-8")
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium, args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1400})
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.set_content(html)
        if args.materials:
            with args.out.open("w", newline="", encoding="utf-8") as out:
                benchmark(page, args.materials, out, args.screenshots)
        else:
            smoke(page, args.screenshots)
            unavailable(browser, html)
        assert not errors, errors
        browser.close()
    print("Offline mesh checks passed.")


if __name__ == "__main__":
    main()
