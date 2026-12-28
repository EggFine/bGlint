"""Capture 9 historical regressions at 1x and 4x, including both reference densities."""

import argparse
import csv
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from motion_replay import measure, ROOT


def rows(file):
    with (ROOT / "docs" / file).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("html", "bakes", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--chromium")
    args = p.parse_args()
    frames = rows("v25/frames.csv")
    paths = rows("v22/paths.csv")
    reports = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=args.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        page.set_content(args.html.read_text(encoding="utf-8"))
        page.locator("#one").click()
        for r in rows("v22/recheck64/paths.csv"):
            idx = paths.index(r)
            poses = [
                [float(f[k]) for k in ("yaw", "pitch", "degrees")]
                for f in frames[12 * idx : 12 * (idx + 1)]
            ]
            tracks = [
                dict(
                    name=str(idx),
                    mesh=r["mesh"],
                    repeat=2,
                    af=af,
                    samples=taps,
                    frames=poses,
                )
                for af in (1, 4)
                for taps in (64, 256)
            ]
            for data in measure(page, args.bakes / r["material"], tracks):
                data["material"] = r["material"]
                reports.append(data)
                print(
                    r["material"],
                    idx,
                    data["anisotropy"],
                    data["samples_per_pixel"],
                    data["delta_log_rmse"],
                    flush=True,
                )
        browser.close()
    args.out.write_text(
        json.dumps(reports, allow_nan=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
