"""Replay the frozen check and held-out motion paths on the same single/radial pair."""

import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from radial import load_pair, ROOT


def subdivide(poses, factor):
    """12 key poses, 11 edges per chunk and one common boundary."""
    if len(poses) != 12 or factor not in (1, 2, 4):
        raise ValueError("Expected 12 key poses and factor 1, 2 or 4")
    result = []
    for a, b in zip(poses, poses[1:]):
        result.append(a)
        for j in range(1, factor):
            result.append([x + (y - x) * j / factor for x, y in zip(a, b)])
    result.append(poses[-1])
    return result


def measure(page, folder, tracks, factor=1):
    peak = load_pair(page, folder, "radial")
    try:
        for t in tracks:
            r = page.evaluate("([t,n])=>Scene.check(t,n)", [t, factor])
            assert r["peak_source"] == peak == r["left"] and r["right"] == "radial"
            assert r["taa"] is False and r["track"] == t["name"]
            assert [
                r["mesh"],
                r["anisotropy"],
                r["repeat"],
                r["samples_per_pixel"],
            ] == [t["mesh"], t["af"], t["repeat"], t["samples"]]
            assert [
                [f["yaw"], f["pitch"], f["light_degrees"]] for f in r["frames"]
            ] == subdivide(t["frames"], factor)
            for field in (
                "inputs",
                "preview",
                "preview_interval_count",
                "preview_median_interval_ms",
                "preview_gpu_ms",
            ):
                r.pop(field, None)
            yield r
    finally:
        page.evaluate("el('scene').close()")
        page.wait_for_function("!el('scExport').getAttribute('href')")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("html", "bakes", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--chromium")
    p.add_argument("--factor", type=int, choices=(1, 2, 4), default=1)
    args = p.parse_args()
    args.out.mkdir(parents=True)
    materials = [
        l.split()[0][:-11]
        for l in (ROOT / "bench/validation26.txt").read_text().splitlines()
        if "_nor_gl.png" in l.split()[0]
    ]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=args.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        page.set_content(args.html.read_text(encoding="utf-8"))
        page.locator("#one").click()
        for stage, path in [
            ("check", "examples/motion.json"),
            ("eval", "docs/v26/paths.json"),
        ]:
            tracks = json.loads((ROOT / path).read_bytes())["tracks"]
            for name in materials:
                output = args.out / (name + "-" + stage + ".json")
                folder = args.bakes / name
                d = json.loads((folder / "guarded.json").read_bytes())
                results = list(measure(page, folder, tracks, args.factor))
                result = dict(
                    material=name, guarded=d["inspection"]["use_radial"], paths=results
                )
                output.write_text(json.dumps(result, allow_nan=False))
                print(stage, name, len(results), flush=True)
        browser.close()


if __name__ == "__main__":
    main()
