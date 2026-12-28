"""Exercise every offline motion report filter and all 36 diagnostic plots."""

from pathlib import Path
import argparse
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
print("Offline motion tables, 36 curves and mobile width checked")
