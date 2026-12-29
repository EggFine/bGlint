"""Reproduce the controlled light experiment. Only the historical texture pairs are read."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import zlib
from motion_replay import measure, ROOT
from playwright.sync_api import sync_playwright

PRIMARY = ("forest_ground_05", "mixed_brick_wall")
INITIAL = PRIMARY + ("coral_ground_02",)
PASSING = ("white_sandstone_bricks", "rock_tile_floor", "wooden_gate")
DOCS = ROOT / "docs"
# Exact little-endian RGBA32UI attachment. RGB = response values, A = coverage.
CAPTURE = """() => {
    const original=WebGL2RenderingContext.prototype.readPixels;
    WebGL2RenderingContext.prototype.readPixels=function(...args) {
        const result=original.apply(this,args);
        if (window.captureRows && args[2]===192 && args[3]===108 &&
            this.getParameter(this.READ_BUFFER)===this.COLOR_ATTACHMENT0 &&
            args[6] instanceof Uint32Array) {
            let raw="";
            const bytes=new Uint8Array(args[6].buffer);
            for(let j=0;j<bytes.length;j+=16384)
                raw+=String.fromCharCode(...bytes.subarray(j,j+16384));
            window.captureRows.push(btoa(raw));
        }
        return result;
    };
}"""


def schedule():
    choices = json.loads((DOCS / "v26/results.json").read_bytes())["materials"]
    extra = [n for n, r in choices.items() if r["guarded"] and n not in INITIAL]
    poses = json.loads((DOCS / "v26/paths.json").read_bytes())["tracks"]
    (base,) = [t for t in poses if t["name"] == "light-flat"]
    (cam,) = [t for t in poses if t["name"] == "camera-flat"]
    for n in INITIAL + tuple(extra) + PASSING:
        yield (
            n,
            False,
            1,
            [
                base,
                dict(base, name="taps", samples=256),
                dict(base, name="isotropic", af=1),
                dict(base, name="sphere", mesh="sphere"),
            ],
        )
        if n in INITIAL:
            yield (
                n,
                False,
                1,
                [
                    dict(base, name="reverse", frames=base["frames"][::-1]),
                    dict(base, name="static", frames=[base["frames"][7]] * 12),
                    dict(cam, name="camera", af=4),
                ],
            )
            for factor in (2, 4):
                yield n, False, factor, [dict(base, name="dense" + str(factor))]
    for r in json.loads((DOCS / "v25/ablations.json").read_bytes()):
        if r["samples_per_pixel"] != 64:
            continue
        import csv

        with (DOCS / "v22/paths.csv").open() as source:
            original = list(csv.DictReader(source))[int(r["track"])]
        if r["anisotropy"] != int(original["af"]):
            continue
        yield (
            r["material"],
            True,
            1,
            [
                dict(
                    name="old" + str(r["track"]),
                    mesh=r["mesh"],
                    af=r["anisotropy"],
                    repeat=r["repeat"],
                    samples=64,
                    frames=[
                        [f[k] for k in ("yaw", "pitch", "light_degrees")]
                        for f in r["frames"]
                    ],
                )
            ],
        )


def collect(a):
    a.output.mkdir(parents=True)
    digest = hashlib.sha256(a.html.read_bytes()).hexdigest()
    with sync_playwright() as pw:
        b = pw.chromium.launch(
            executable_path=a.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        page = b.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        page.set_content(a.html.read_text(encoding="utf-8"))
        page.locator("#one").click()
        page.evaluate(CAPTURE)
        for material, old, factor, tracks in schedule():
            folder = (a.old if old else a.bakes) / material
            full = material in PRIMARY and tracks[0]["name"] == "light-flat"
            page.evaluate("enabled=>window.captureRows=enabled?[]:null", full)
            for run in measure(page, folder, tracks, factor):
                tag = material + "--" + run["track"]
                run.update(material=material, studio_sha256=digest, chromium=b.version)
                if full and run["track"] in ("light-flat", "taps"):
                    chunks = page.evaluate("()=>window.captureRows.splice(0)")
                    assert len(chunks) == 12, len(chunks)
                    raw = b"".join(base64.b64decode(r) for r in chunks)
                    assert len(raw) == 12 * 192 * 108 * 16
                    (a.output / (tag + ".zlib")).write_bytes(zlib.compress(raw, 3))
                    run["raw_sha256"] = hashlib.sha256(raw).hexdigest()
                    if run["track"] == "taps":
                        page.evaluate("()=>window.captureRows=null")
                (a.output / (tag + ".json")).write_text(
                    json.dumps(run, allow_nan=False)
                )
                print(tag, run["motion"]["status"], flush=True)
        b.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("html", "bakes", "old", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--chromium")
    collect(parser.parse_args())
