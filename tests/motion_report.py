"""Exercise every offline motion report filter and all 36 diagnostic plots."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("html", type=Path)
p.add_argument("--chromium")
p.add_argument("--screenshot")
args = p.parse_args()
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=args.chromium)
    page = b.new_page(offline=True, viewport={"width": 1160, "height": 980})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_content(args.html.read_text(encoding="utf-8"))
    assert "10 → 11" in page.locator("#pair").text_content()
    assert "23.26%" in page.locator("#terms").text_content()
    if args.screenshot:
        page.screenshot(path=args.screenshot, full_page=True)
    assert page.locator("#decision").inner_text()
    assert page.locator("#heldMaterial option").count() == 24
    assert page.locator("#holdSummary tr").count() == 4
    assert page.locator("#heldRows tr.focused").count() == 1
    for kind, n in [("light", 4), ("camera", 4), ("joint", 4), ("all", 12)]:
        page.locator(f"[data-motion={kind}]").click()
        page.locator("#jumpWorst").click()
        assert page.locator("#heldRows tr").count() == n
        assert page.locator("#heldRows tr.focused").count() == 1
    for i in range(24):
        page.locator("#heldMaterial").select_option(index=i)
        assert page.locator("#heldRows a").count() == 12
    with page.expect_download() as download:
        page.locator("#heldRows a").first.click()
    replay = json.loads(Path(download.value.path()).read_bytes())
    assert replay["schema"] == "bglint-motion-1" and len(replay["tracks"]) == 1
    assert len(replay["tracks"][0]["frames"]) == 12

    def narrow():
        page.set_viewport_size({"width": 360, "height": 740})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 1160, "height": 980})

    narrow()
    page.locator("[data-view=angular]").click()
    assert page.locator("#splitMaterial option").count() == 31
    assert page.locator("#splitGroups tr").count() == 4
    assert page.locator("#splitPlot polyline").count() == 2
    page.locator("#splitTrack").select_option("static")
    assert page.locator("#splitPath").is_hidden()
    page.locator("#splitMaterial").select_option("mixed_brick_wall")
    page.locator("#splitTrack").select_option("dense4")
    assert page.locator("#splitPair option").count() == 44
    worst = page.locator("#splitPair").input_value()
    page.locator("#splitPair").select_option("45")
    assert "44 → 45" in page.locator("#splitReadout").inner_text()
    page.locator("#splitJump").click()
    assert page.locator("#splitPair").input_value() == worst
    with page.expect_download() as download:
        page.locator("#splitPath").click()
    track = json.loads(Path(download.value.path()).read_bytes())["tracks"][0]
    assert len(track["frames"]) == 12 and track["frames"][0][2] == -148
    narrow()
    page.locator("[data-view=controls]").click()
    total = 0
    edges = 0
    for i in range(page.locator("#focusMaterial option").count()):
        page.locator("#focusMaterial").select_option(index=i)
        count = page.locator("#termCase option").count()
        assert page.locator("#controlled tr").count() == count
        total += count
        for j in range(count):
            page.locator("#termCase").select_option(index=j)
            edges += page.locator("#edge option").count() - 1
            assert page.locator("#weights tr").count() == 2
            cross, power, diff = [
                float(page.locator(k).text_content())
                for k in ("#cross", "#squared", "#difference")
            ]
            assert abs(cross + power - diff) < 0.000002
    assert total == 72 and edges == 924
    page.locator("#focusMaterial").select_option("forest_ground_05")
    page.locator("#termCase").select_option("dense4")
    assert page.locator("#edge option").count() == 45
    page.locator("#edge").select_option("44")
    assert "44 → 45" in page.locator("#edge option:checked").text_content()
    narrow()
    page.locator("[data-view=history]").click()
    page.locator("summary").click()
    for name, count in [("all", 12), ("camera", 4), ("light", 4), ("joint", 4)]:
        page.locator(f"[data-k={name}]").click()
        assert page.locator("#tracks tr").count() == count
        assert page.locator("#summary tr").count() == 4
    for i in range(9):
        page.locator("#case").select_option(index=i)
        for af in ["1", "4"]:
            page.locator("#af").select_option(af)
            for samples in ["64", "256"]:
                page.locator("#samples").select_option(samples)
                assert page.locator("#trace circle").count() == 22
                assert page.locator("#terms tr").count() == 6
    page.set_viewport_size({"width": 360, "height": 740})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    b.close()
print(
    "Checked 288 held paths, track download, 72 controls, 36 historical curves and mobile widths"
)
