"""Reproduce the frozen 2.14 fixed-camera sweeps on the original pairs."""

import argparse
import base64
import hashlib
import json
import tempfile
import zlib
from pathlib import Path

from light_study import CAPTURE, schedule
from motion_replay import measure
from playwright.sync_api import sync_playwright
from sweep_protocol import files, manifest, sha, variants


def save(page, folder, output, name, factor, tracks, source):
    todo = [
        t for t in tracks if not (output / (name + "--" + t["name"] + ".json")).exists()
    ]
    if not todo:
        return
    page.evaluate("()=>window.captureRows=[]")
    for run in measure(page, folder, todo, factor):
        key = name + "--" + run["track"]
        chunks = page.evaluate("()=>window.captureRows.splice(0)")
        raw = b"".join(base64.b64decode(r) for r in chunks)
        assert (
            len(chunks) == len(run["frames"])
            and len(raw) == len(chunks) * 192 * 108 * 16
        )
        run.update(material=name, raw_sha256=hashlib.sha256(raw).hexdigest(), **source)
        (output / (key + ".zlib")).write_bytes(zlib.compress(raw, 1))
        tmp = output / (key + ".tmp")
        tmp.write_text(json.dumps(run, allow_nan=False))
        tmp.replace(output / (key + ".json"))
        print(key, flush=True)
    page.evaluate("()=>window.captureRows=null")


def main(a):
    a.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(
            executable_path=a.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        source = dict(studio_sha256=sha(a.html), chromium=browser.version)
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        page.set_content(a.html.read_text(encoding="utf-8"))
        page.locator("#one").click()
        page.evaluate(CAPTURE)
        folder = Path(tmp)
        for r in manifest():
            for k, p in zip(("auto", "radial"), files(r, a.bakes, a.paired)):
                (folder / (k + ".ktx2")).write_bytes(p.read_bytes())
            (folder / "guarded.json").write_text(
                json.dumps(dict(peak_source=r["peak"]))
            )
            for n, tracks in variants(r):
                save(page, folder, a.output, r["material"], n, tracks, source)
        for name, old, n, tracks in schedule():
            if old and tracks[0]["name"] == "old1":
                save(page, a.old / name, a.output, name, n, tracks, source)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("html", "bakes", "paired", "old", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--chromium")
    main(parser.parse_args())
