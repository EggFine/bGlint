"""Run the 1K rock comparison in an isolated Chromium process and export 24 timed pairs."""
import argparse
import json
from pathlib import Path
import shutil

from playwright.sync_api import Error, sync_playwright

from timing_report import GPU, SOFTWARE, renderer_identified, validate


def capture(page, html, method):
    page.set_content(html)
    loc = page.locator
    loc('[data-demo="3"]').click()
    page.wait_for_function("assessment || el('status').classList.contains('problem')", timeout=180000)
    if not loc("#openScene").is_enabled():
        raise RuntimeError(loc("#status").text_content())
    loc("#openScene").click()
    if loc("#sceneAlert").text_content():
        raise RuntimeError(loc("#sceneAlert").text_content())
    for control, value in (("scMesh", "plane"), ("scBase", "single"), ("scChoice", method),
                           ("scAF", "4")):
        loc("#" + control).select_option(value)
    loc("#scTime").click()
    page.wait_for_function("!el('scMesh').disabled", timeout=120000)
    if not loc("#scTimeExport").get_attribute("href"):
        raise RuntimeError(loc("#scTimeNote").text_content())
    with page.expect_download() as download:
        loc("#scTimeExport").click()
    report = json.loads(download.value.path().read_bytes())
    expected = {"inputs": ["rocks_ground_01_nor_gl.png", "rocks_ground_01_Rough.png"],
                "mesh": "plane", "left": "joint", "peak_source": "joint", "right": method,
                "texture_size": [1024, 1024], "repeat": 2, "anisotropy": 4, "light_degrees": 32,
                "distance": 3.3, "compression": None, "clock": GPU}
    if report["camera_yaw_pitch_radians"][0] != [0.54, 0.36]:
        raise ValueError("Unexpected initial camera pose")
    for key, value in expected.items():
        if report[key] != value:
            raise ValueError(f"Unexpected {key} in the rock comparison: {report[key]}")
    return report


def measure(args):
    # Limit the developer extension to this short-lived, offline browser.
    flags = ["--enable-webgl-developer-extensions"]
    if args.software_test:
        flags += ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"]
    else:
        flags += ["--enable-gpu"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium, args=flags,
                                     headless=args.headless or args.software_test)
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1110})
        renderer = page.evaluate("""() => {
            const gl = document.createElement("canvas").getContext("webgl2");
            if (!gl || !gl.getExtension("EXT_disjoint_timer_query_webgl2"))
                throw Error("WebGL 2 timer queries unavailable");
            const af = gl.getExtension("EXT_texture_filter_anisotropic");
            if (!af || gl.getParameter(af.MAX_TEXTURE_MAX_ANISOTROPY_EXT) < 4)
                throw Error("4x anisotropic filtering unavailable");
            const info = gl.getExtension("WEBGL_debug_renderer_info");
            return info && gl.getParameter(info.UNMASKED_RENDERER_WEBGL);
        }""")
        if not renderer_identified(renderer):
            raise ValueError("Renderer identity unavailable")
        print(browser.version, renderer, flush=True)
        if bool(SOFTWARE.search(renderer)) != args.software_test:
            raise ValueError("Renderer does not match the requested hardware or software test")
        report = capture(page, args.html.read_text(encoding="utf-8"), args.method)
        report["chromium_version"] = browser.version
        report["driver_reported_by_operator"] = args.driver
        browser.close()
    if report["renderer"] != renderer or report["software_renderer_detected"] != args.software_test:
        raise ValueError("Unexpected renderer in exported timings")
    validate(report, require_device_timer=not args.software_test)
    if args.software_test:
        try:
            validate(report, require_device_timer=True)
        except ValueError:
            pass
        else:
            raise ValueError("Software timings incorrectly accepted as device results")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path, help="Trusted local Studio build")
    parser.add_argument("out", type=Path, help="New report file")
    parser.add_argument("--method", choices=("directional", "radial"), default="directional")
    parser.add_argument("--driver", help="Driver version from the host, recorded separately from WebGL")
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=1,
                        help="Launch a fresh browser per run, adding -1, -2, ... to the filenames")
    parser.add_argument("--chromium", default=shutil.which("chromium") or shutil.which("google-chrome"))
    parser.add_argument("--headless", action="store_true", help="Use a headless browser for device tests")
    parser.add_argument("--software-test", action="store_true",
                        help="Test timer queries on SwiftShader instead of collecting hardware results")
    args = parser.parse_args()
    files = [args.out] if args.runs == 1 else [
        args.out.with_name(f"{args.out.stem}-{i+1}{args.out.suffix}") for i in range(args.runs)]
    for target in files:
        if target.exists():
            parser.error(f"Output already exists: {target}")
    try:
        renderer = None
        for target in files:
            report = measure(args)
            if renderer is not None and report["renderer"] != renderer:
                raise ValueError("Renderer changed between runs")
            renderer = report["renderer"]
            with target.open("x", encoding="utf-8") as out:
                json.dump(report, out, ensure_ascii=False, indent=2)
                out.write("\n")
            print("Validated", len(report["pairs"]), "pairs using", report["clock"], "in", target)
    except (Error, ValueError, RuntimeError, KeyError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
