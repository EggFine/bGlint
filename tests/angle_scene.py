"""Optional integration test on the original two 2.6 texture pairs and a built Studio."""

import argparse
import csv
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from motion_replay import measure
from sweep_protocol import files, manifest, variants


def check(a):
    with (ROOT / "docs/v214/sweeps.csv").open() as f:
        reference = {(r["material"], r["track"]): r for r in csv.DictReader(f)}
    result = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(
            executable_path=a.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        page = b.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        page.set_content(a.html.read_text(encoding="utf-8"))
        page.locator("#one").click()
        for m in manifest():
            if m["group"] != "primary":
                continue
            files(m, a.bakes, None)
            name = m["material"]
            for n, tracks in variants(m):
                for r in measure(page, a.bakes / name, tracks[:2], n):
                    orig = reference[name, r["track"]]
                    new = r["diagnosis"]["angular"]
                    assert new["pixels"] * new["poses"] == int(orig["covered"])
                    assert all(
                        abs(new[key] - float(orig[key])) < 1e-10
                        for key in ("mean_only_h", "varying_only_h")
                    )
                    assert page.locator("#scAngles option").count() == n * 11
                    assert page.locator("#scAngles").input_value() == orig["worst_end"]
                    page.locator("#scAngles").select_option(str(n * 11 + 1))
                    page.locator("#scJumpPair").click()
                    assert int(page.locator("#scFrame").input_value()) == n * 11 + 1
                    result.append(
                        {
                            "material": name,
                            "track": r["track"],
                            "frames": n * 11 + 1,
                            "mean_only_h": new["mean_only_h"],
                            "varying_only_h": new["varying_only_h"],
                            "worst_end": int(orig["worst_end"]),
                        }
                    )
                    print(name, r["track"], new["poses"], flush=True)
        b.close()
    assert len(result) == 8
    with a.output.open("x") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("html", "bakes", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--chromium")
    check(p.parse_args())
