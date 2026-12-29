"""Prepare and replay the prospectively specified 2.11 candidate."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import bglint_verify as verify


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, allow_nan=False)


def manifest(inputs, download=False):
    records = [
        row.split()
        for row in (ROOT / "bench/validation211.txt").read_text().splitlines()
    ]
    for file, h, url in records:
        target = inputs / file
        if download and not target.exists():
            from urllib.request import urlopen

            with urlopen(url, timeout=60) as response:
                data = response.read(32 * 1024 * 1024 + 1)
            if sha256(data).hexdigest() != h:
                raise ValueError("Unexpected downloaded content for " + file)
            inputs.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as f:
                f.write(data)
        if digest(target) != h:
            raise ValueError(file)
    jobs = [
        {
            "name": file[:-11],
            "method": "guarded",
            "comparison": True,
            "normal": file,
            "roughness": file[:-11] + "_Rough.png",
        }
        for file, _, _ in records
        if file.endswith("_nor_gl.png")
    ]
    assert len(jobs) == 24 and {
        j[k] for j in jobs for k in ("normal", "roughness")
    } == {x[0] for x in records}
    return {"schema": 1, "jobs": jobs}


def prepare(work, batch, out):
    import subprocess

    from limit_signal import constrain

    report = read(batch / "report.json")
    if out == "paired":
        jobs = manifest(work / "inputs")["jobs"]
        assert [j["name"] for j in jobs] == [j["name"] for j in report["jobs"]]
        for source, baked in zip(jobs, report["jobs"]):
            for k in ("normal", "roughness"):
                assert (
                    digest(work / "inputs" / source[k]) == baked["inputs"][k]["sha256"]
                )
    else:
        assert [j["name"] for j in report["jobs"]] == ["tile4k"]
    dest = work / ("payloads-" + out)
    dest.mkdir()
    records = {}
    for job in report["jobs"]:
        name = job["name"]
        files = verify.pair(batch, job)
        single, radial = files[verify.SINGLE], files[verify.RADIAL]
        folder = dest / name
        for arm in ("original", "bounded"):
            d = folder / arm
            d.mkdir(parents=True)
            (d / "auto.ktx2").hardlink_to(single)
            write(d / "guarded.json", job["bake"])
        (folder / "original/radial.ktx2").hardlink_to(radial)
        target = folder / "bounded/radial.ktx2"
        stats = constrain(single, radial, target)
        subprocess.run(["ktx", "validate", "--warnings-as-errors", target], check=True)
        records[name] = {
            "guarded": job["bake"]["inspection"]["use_radial"],
            "peak": job["bake"]["peak_source"],
            "single": digest(single),
            "radial": digest(radial),
            "candidate": stats,
            "bake_ms": job["bake"]["bake_ms"],
            "job_ms": job["wall_ms"],
            "inputs": job["inputs"],
        }
        print("validated", name, flush=True)
    write(
        dest / "pairs.json",
        {"cli": report["cli_sha256"], "threads": report["threads"], "records": records},
    )


def screen(work, html, chromium):
    """Freeze a real project-wide --single list before reading any evaluation path."""
    import subprocess

    check = read(ROOT / "examples/motion.json")
    check["tracks"] = [t for t in check["tracks"] if t["name"] == "check-light"]
    assert len(check["tracks"]) == 1
    path = work / "check.json"
    if not path.exists():
        write(path, check)
    assert read(path) == check
    cmd = [
        sys.executable,
        ROOT / "tools/bglint_verify.py",
        work / "paired",
        "--html",
        html,
        "--paths",
        path,
        "--software",
    ]
    if chromium:
        cmd.extend(["--chromium", chromium])
    first, second = work / "check-original", work / "check-project"
    if not first.exists():
        subprocess.run([*cmd, "--out", first], check=True)
    before = verify.snapshot(first)
    override = [
        j["name"]
        for j in before["jobs"]
        if j["layout"] == verify.RADIAL and j["status"] != "pass"
    ]
    if not second.exists():
        for name in override:
            cmd.extend(["--single", name])
        subprocess.run(
            [*cmd, "--previous", first, "--baseline", first, "--out", second],
            check=True,
        )
    return validate_screen(work, html)


def validate_screen(work, html=None):
    a, b = [
        verify.snapshot(work / name) for name in ("check-original", "check-project")
    ]
    assert (
        a["tracks"]
        == b["tracks"]
        == [
            t
            for t in read(ROOT / "examples/motion.json")["tracks"]
            if t["name"] == "check-light"
        ]
    )
    assert (
        a["backend"] == b["backend"]
        and (html is None or a["backend"]["studio"] == digest(html))
        and a["backend"]["repeats"] == 2
    )
    pairs = read(work / "payloads-paired/pairs.json")
    assert pairs["cli"] == a["backend"]["cli"] and len(pairs["records"]) == 24
    assert [j["name"] for j in a["jobs"]] == list(pairs["records"])
    for j, k in zip(a["jobs"], b["jobs"], strict=True):
        pair = pairs["records"][j["name"]]
        assert (
            j["name"] == k["name"]
            and j["binding"] == k["binding"]
            and j["binding"]["inputs"] == pair["inputs"]
        )
        assert {v["sha256"] for v in j["binding"]["outputs"].values()} == {
            pair["single"],
            pair["radial"],
        }
        assert (j["layout"] == verify.RADIAL) == pair["guarded"] and not j[
            "manual_single"
        ]
        assert j["status"] == k["status"] and k["manual_single"] == (
            pair["guarded"] and j["status"] != "pass"
        )
        assert (
            k["checks"][0]["reused"]
            and j["checks"][0]["runs"] == k["checks"][0]["runs"]
        )
    return b


def evaluate(work, html, chromium):
    from motion_replay import measure
    from playwright.sync_api import sync_playwright

    project = screen(work, html, chromium)
    out = work / "heldout"
    out.mkdir(exist_ok=True)
    tracks = verify.protocol(read(ROOT / "docs/v211/paths.json"))
    root = work / "payloads-paired"
    pairs = read(root / "pairs.json")["records"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        assert browser.version == project["backend"]["browser"]
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        page.set_content(html.read_text(encoding="utf-8"))
        page.locator("#one").click()
        for job in project["jobs"]:
            name = job["name"]
            pair = pairs[name]
            for arm in ["original", "bounded"] if pair["guarded"] else ["original"]:
                folder = root / name / arm
                assert digest(folder / "auto.ktx2") == pair["single"]
                expected = (
                    pair["radial"] if arm == "original" else pair["candidate"]["sha256"]
                )
                assert digest(folder / "radial.ktx2") == expected
                target = out / f"{name}--{arm}.json"
                if not target.exists():
                    runs = []
                    for r, t in zip(measure(page, folder, tracks), tracks, strict=True):
                        verify.score(r, t)
                        runs.append(r)
                        print(name, arm, r["track"], flush=True)
                    write(
                        target,
                        {
                            "material": name,
                            "arm": arm,
                            "backend": project["backend"],
                            "single": pair["single"],
                            "radial": expected,
                            "manual_single": job["manual_single"],
                            "paths": runs,
                        },
                    )
        browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    sub = p.add_subparsers(dest="action", required=True)
    inputs = sub.add_parser("manifest")
    inputs.add_argument(
        "--download",
        action="store_true",
        help="Download missing public Poly Haven PNGs and verify digests",
    )
    inputs.add_argument(
        "--tile",
        type=Path,
        help="Also reference the 4096 PNG pair from bench/compute.py",
    )
    sub.add_parser("paired")
    sub.add_parser("4k")
    test = sub.add_parser("evaluate")
    test.add_argument("html", type=Path)
    test.add_argument("--chromium")
    a = p.parse_args()
    if a.action == "manifest":
        write(a.work / "inputs/held.json", manifest(a.work / "inputs", a.download))
        if a.tile:
            job = {"name": "tile4k", "method": "guarded", "comparison": True}
            for channel in ("normal", "roughness"):
                job[channel] = str(
                    (a.tile / f"4096-{channel}.png").resolve(strict=True)
                )
            write(a.work / "4k.json", {"schema": 1, "jobs": [job]})
    elif a.action == "evaluate":
        evaluate(a.work, a.html, a.chromium)
    else:
        prepare(a.work, a.work / a.action, a.action)
