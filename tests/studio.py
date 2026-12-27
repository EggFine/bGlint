"""Optional offline browser test. Requires Playwright and a Chromium executable."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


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

    def wait():
        page.wait_for_function("!document.getElementById('bake').classList.contains('busy')",
                               timeout=30000)

    def successful():
        wait()
        assert "已完成" in status.text_content(), status.text_content()

    def save(index, name):
        with page.expect_download(timeout=6000) as received:
            loc("#save"+str(index)).click()
        path = folder / name
        received.value.save_as(path)
        if validator := shutil.which("ktx"):
            subprocess.run([validator, "validate", "--warnings-as-errors", path], check=True)
        return path

    assert float(loc("#score1").text_content()) < float(loc("#score0").text_content()) * .1
    # At high LOD a regular sampling grid would hit only even columns
    # of the alternating groove preset and erase one of the two peaks.
    for width, height in [(256, 256), (8192, 1), (1, 8192)]:
        count, mass, even = page.evaluate("""([w,h]) => {
            const {cells} = footprint({w,h}, {w:1,h:1}, 0, 0);
            return [cells.length, cells.reduce((s, [k,a]) => s+a, 0),
                    cells.reduce((s, [k,a]) => s+(k%2 === 0 ? a : 0), 0)]
        }""", [width, height])
        assert count <= 4096 and abs(1-mass) < 1e-10 and abs(even-.5) < .02
    for w in (390, 1420):
        page.set_viewport_size({"width": w, "height": 1030})
        assert page.evaluate("document.documentElement.scrollWidth") <= w
        if screenshots:
            page.screenshot(path=screenshots / f"studio-{w}.png", full_page=True)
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
    page.wait_for_function('document.querySelector("#lv").textContent==="LOD 3"')
    loc("#angle").press("ArrowRight")
    page.wait_for_function('document.querySelector("#deg").textContent==="1°"')
    loc("#bake").click()
    successful()
    print("Rebaked the default material")
    loc('[data-demo="1"]').click()
    successful()
    assert loc("#title").text_content() == "混合光泽"
    loc('[data-demo="2"]').click()
    successful()
    print("Checked all three presets")
    # Cancel in the same event loop turn so this works even for a tiny material.
    page.evaluate("()=>{const b=document.querySelector('#bake');b.click();b.click()}")
    assert "已取消" in status.text_content()
    assert loc("#save1").get_attribute("href") is None
    loc('[data-demo="0"]').click()
    n, r = ROOT / "examples/normal.png", ROOT / "examples/roughness.png"
    loc("#file0").set_input_files(n)
    loc("#bake").click()
    wait()
    assert "尺寸不同" in status.text_content(), status.text_content()
    loc("#file1").set_input_files(r)
    loc("#bake").click()
    successful()
    for i, mode in enumerate(("fit", "dual")):
        web = save(i, mode + "-browser.ktx2")
        expected = folder / (mode + "-native.ktx2")
        subprocess.run([native.resolve(), n, r, "-o", expected, "--method", mode], check=True)
        assert web.read_bytes() == expected.read_bytes(), f"{mode} output differs"
    print("Recovered from a mismatched pair and matched native bytes in both downloads")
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
