"""Verify a paired bGlint batch in an offline Studio. Publishing requires --policy block."""

import argparse
import hashlib
import html
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile
from pathlib import Path

from bglint_batch import content, digest_file
import bglint_review as review_report

SINGLE = "single-xyz-r-v1"
RADIAL = "radial-xyz-peak-v1"
VERSION = "bglint-verify-1"
NAME = r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def protocol(data):
    require(
        isinstance(data, dict)
        and set(data) == {"schema", "tracks"}
        and data["schema"] == "bglint-motion-1",
        "Expected bglint-motion-1",
    )
    tracks = data["tracks"]
    require(
        isinstance(tracks, list) and 1 <= len(tracks) <= 128, "Expected 1 to 128 tracks"
    )
    seen = set()
    for t in tracks:
        require(
            isinstance(t, dict)
            and set(t) == {"name", "mesh", "af", "repeat", "samples", "frames"},
            "Unknown track fields",
        )
        name = t["name"]
        require(
            isinstance(name, str) and re.fullmatch(NAME, name) and name not in seen,
            "Invalid or duplicate track name",
        )
        seen.add(name)
        require(t["mesh"] in ("bottle", "plane", "sphere", "ring"), "Invalid mesh")
        for key, choices in [
            ("af", (1, 4, 8, 16)),
            ("repeat", (1, 2, 4, 8)),
            ("samples", (64, 256)),
        ]:
            require(type(t[key]) is int and t[key] in choices, "Invalid " + key)
        require(
            isinstance(t["frames"], list) and len(t["frames"]) == 12,
            "Expected 12 poses",
        )
        for f in t["frames"]:
            require(
                isinstance(f, list)
                and len(f) == 3
                and all(map(number, f))
                and abs(f[0]) <= 2 * math.pi
                and abs(f[1]) < math.pi / 2
                and abs(f[2]) <= 360,
                "Expected [yaw rad, pitch rad, light degrees]",
            )
        require(
            any(f != t["frames"][0] for f in t["frames"]),
            "A static control cannot certify motion",
        )
    return tracks


def check_ktx(path, record, layout):
    require(
        not path.is_symlink() and content(path) == record, "Missing or changed KTX2"
    )
    with path.open("rb") as f:
        header = f.read(80)
        require(
            header[:12] == bytes.fromhex("ab4b5458203230bb0d0a1a0a"),
            "Invalid KTX2 signature",
        )
        fmt, size, w, h, depth, layers, faces, levels, compression = struct.unpack_from(
            "<9I", header, 12
        )
        require(
            (fmt, size, depth, layers, faces, compression) == (37, 1, 0, 0, 1, 0)
            and 0 < w <= 4096
            and 0 < h <= 4096
            and levels == max(w, h).bit_length(),
            "Expected full linear RGBA8 mip chain up to 4K",
        )
        start, length = struct.unpack_from("<II", header, 56)
        require(
            length <= 4096 and start + length <= record["bytes"], "Bad KTX metadata"
        )
        levels_data = f.read(24 * levels)
        f.seek(start)
        writer = f.read(length)
        require(
            b"KTXwriter\x00bGlint " in writer
            and (b" (" + RADIAL.encode() + b")" in writer) == (layout == RADIAL),
            "Layout mismatch",
        )
        end = record["bytes"]
        for i in range(levels):
            offset, count, raw = struct.unpack_from("<QQQ", levels_data, 24 * i)
            require(
                offset + count == end
                and count == raw == 4 * max(1, w >> i) * max(1, h >> i),
                "Invalid mip index",
            )
            end = offset
        require(end >= start + length, "Invalid KTX payload")
    return [w, h]


def pair(folder, job):
    name = job["name"]
    b = job["bake"]
    require(
        job["options"].get("comparison") is True
        and b["method"] == "guarded"
        and b["peak_source"] in ("fit", "vmf", "refine", "joint", "box"),
        "Expected a guarded comparison job",
    )
    radial = b["inspection"]["use_radial"]
    require(
        type(radial) is bool
        and b["layout"] == (RADIAL if radial else SINGLE)
        and b["comparison_layout"] == (SINGLE if radial else RADIAL),
        "Inconsistent decoder pair",
    )
    paths = {}
    for layout, suffix in zip(
        (b["layout"], b["comparison_layout"]), (".ktx2", "-second.ktx2")
    ):
        file = name + suffix
        path = folder / file
        require(
            check_ktx(path, job["outputs"][file], layout) == [b["width"], b["height"]],
            "Pair size mismatch",
        )
        paths[layout] = path
    return paths


def score(run, track):
    """Recompute both weighted RMSEs independently, including zero references."""
    frames = run["frames"]
    require(
        len(frames) == 12 and run["resolution"] == [192, 108] and run["taa"] is False,
        "Missing frames or invalid reference",
    )
    require(
        (
            run["mesh"],
            run["repeat"],
            run["anisotropy"],
            run["samples_per_pixel"],
            run["track"],
        )
        == (
            track["mesh"],
            track["repeat"],
            track["af"],
            track["samples"],
            track["name"],
        ),
        "Wrong sample settings",
    )
    for i, f in enumerate(frames):
        require(
            [f["yaw"], f["pitch"], f["light_degrees"]] == track["frames"][i],
            "Pose mismatch",
        )
        require(
            type(f["pixels"]) is int
            and 64 <= f["pixels"] <= 192 * 108
            and type(f["overlap"]) is int,
            "Insufficient coverage",
        )
        if i:
            smaller = min(f["pixels"], frames[i - 1]["pixels"])
            require(
                max(64, 0.1 * smaller) <= f["overlap"] <= smaller,
                "Insufficient overlap",
            )
        else:
            require(
                f["overlap"] == 0 and f["delta_rmse"] is None, "Unexpected first delta"
            )
    over = False
    for key, weight, den, total in (
        ("rmse", "pixels", "covered", "log_rmse"),
        ("delta_rmse", "overlap", "overlap", "delta_log_rmse"),
    ):
        fs = [f for f in frames if f[weight]]
        require(sum(f[weight] for f in fs) == run[den], "Denominator mismatch")
        for p in [run[total], *[f[key] for f in fs]]:
            require(
                len(p) == 2 and all(number(x) and x >= 0 for x in p), "Invalid RMSE"
            )
        for j in range(2):
            rms = math.sqrt(sum(f[key][j] ** 2 * f[weight] for f in fs) / run[den])
            require(math.isclose(rms, run[total][j], rel_tol=1e-9), "RMSE mismatch")
        over |= run[total][1] > 1.01 * run[total][0]
    status = "exceeded" if over else "pass"
    require(run["motion"]["status"] == status, "Studio verdict mismatch")
    return status


def assess(runs, track, repeats):
    try:
        require(len(runs) == repeats and repeats >= 2, "Missing repeat")
        verdicts = {score(r, track) for r in runs}
        require(len(verdicts) == 1, "Unstable verdict")
        for run in runs[1:]:
            for a, b in zip(runs[0]["frames"], run["frames"]):
                require(
                    (a["pixels"], a["overlap"]) == (b["pixels"], b["overlap"]),
                    "Unstable coverage",
                )
                for field in ("rmse", "delta_rmse"):
                    require(
                        all(
                            math.isclose(x, y, rel_tol=1e-4, abs_tol=1e-9)
                            for x, y in zip(a[field] or [], b[field] or [])
                        ),
                        "Unstable repeats",
                    )
        return verdicts.pop(), None
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
        return "inconclusive", str(exc)


def open_pair(page, paths, bake):
    page.evaluate("""() => {
        const picker = document.createElement('input');
        picker.type='file'; picker.multiple=true; picker.id='pairInput'; document.body.append(picker);
    }""")
    page.locator("#pairInput").set_input_files([paths[SINGLE], paths[RADIAL]])
    return page.evaluate(
        """async peak=>{
        const [base,radial]=await Promise.all([...el('pairInput').files].map(
            async f=>parseKTX(await f.arrayBuffer(),1,4096*4096)));
        el('pairInput').remove();
        assessment.single=peak; assessment.selected=peak;
        Scene.set(modes.map(m=>m==='radial'?radial:base));
        el('scTAA').checked=false; el('scBase').value='single'; el('openScene').click();
        if (el('sceneAlert').textContent) throw Error(el('sceneAlert').textContent);
        return Scene.device();
    }""",
        bake["peak_source"],
    )


def measure(page, track, job, device, repeats):
    runs = []
    for _ in range(repeats):
        r = page.evaluate("t=>Scene.check(t)", track)
        require(
            r["renderer"] == device["renderer"]
            and r["left"] == r["peak_source"] == job["bake"]["peak_source"]
            and r["right"] == "radial",
            "Wrong renderer or decoder",
        )
        for field in (
            "inputs",
            "channel",
            "flip_y",
            "preview",
            "preview_gpu_ms",
            "preview_interval_count",
            "preview_median_interval_ms",
        ):
            r.pop(field, None)
        runs.append(r)
    return runs


def close_pair(page):
    # Release textures before configuring the next material, even if no
    # report URL was created (e.g. a missing AF mode).
    page.evaluate("""async () => {
        const panel = el("scene");
        if (panel.open) await new Promise(resolve => {
            panel.addEventListener("close", resolve, {once:true});
            panel.close();
        });
    }""")


def review(page, backend, args, job, tracks, cache, initialized=False):
    # Verify both files on every hit. Query the live context, but avoid
    # transferring mip chains to Chromium if every path can be reused.
    paths = pair(args.batch, job)
    opened = not (initialized and cache)
    device = (
        open_pair(page, paths, job["bake"])
        if opened
        else page.evaluate("Scene.device()")
    )
    require(device.get("version") and device.get("renderer"), "Missing WebGL device")
    binding = {
        "key": job["key"],
        "inputs": job["inputs"],
        "options": job["options"],
        "outputs": job["outputs"],
        "peak_source": job["bake"]["peak_source"],
        "guarded": job["bake"]["layout"],
        "device": device,
    }
    checks = []
    for t in tracks:
        key = digest([backend, binding, t])
        prev = cache.get(key, {})
        reused = False
        if (
            isinstance(prev, dict)
            and prev.get("runs")
            and digest(prev["runs"]) == prev.get("sha256")
        ):
            status, reason = assess(prev["runs"], t, args.repeats)
            if status != "inconclusive":
                runs = prev["runs"]
                reused = True
        if not reused:
            if not opened:
                actual = open_pair(page, paths, job["bake"])
                require(actual == device, "WebGL device changed during review")
                opened = True
            try:
                runs = measure(page, t, job, device, args.repeats)
                status, reason = assess(runs, t, args.repeats)
            except (
                RuntimeError,
                ValueError,
                KeyError,
                TypeError,
                args.browser_error,
            ) as exc:
                runs, status, reason = [], "inconclusive", str(exc).splitlines()[0]
        checks.append(
            {
                "key": key,
                "track": t["name"],
                "status": status,
                "reason": reason,
                "reused": reused,
                "runs": runs,
                "sha256": digest(runs),
            }
        )
    if opened:
        close_pair(page)
    return binding, checks, paths


def table(report):
    def pair_text(values):
        a, b = values
        percent = f"{100 * (b / a - 1):+.2f}%" if a else "—"
        return f"{a:.6g} → {b:.6g}<br><small>{b - a:+.3g} · {percent}</small>"

    tracks = {t["name"]: t for t in report["tracks"]}
    state = {"pass": "未超限", "exceeded": "超限", "inconclusive": "证据不足"}
    body = []
    esc = html.escape
    for j in report["jobs"]:
        body.append(review_report.details(j))
        body.append(
            "<div><table><thead><tr><th>轨迹 / 类型</th><th>AF / 采样</th><th>高光 RMSE</th><th>帧间 RMSE</th><th>最差帧 / 帧对</th><th>判断</th></tr></thead><tbody>"
        )
        for c in j["checks"]:
            r = c["runs"][0] if c["runs"] else None
            cells = ["—"] * 4
            name = esc(c["track"])
            if r and c["status"] != "inconclusive":
                name += " · " + esc(r["path"])
                m = r["motion"]
                end = m["worst_pair"]["frame"]
                cells = [
                    f"{r['anisotropy']}× / {r['samples_per_pixel']}",
                    pair_text(r["log_rmse"]),
                    pair_text(r["delta_log_rmse"]),
                    f"{m['worst_frame']['frame']} / {end - 1} → {end}",
                ]
            name += review_report.track_link(tracks[c["track"]])
            body.append(
                "<tr><td>"
                + "</td><td>".join([name, *cells])
                + f'</td><td class="{c["status"]}">'
                + state[c["status"]]
                + " "
                + esc(c["reason"] or "")
                + "</td></tr>"
            )
        body.append("</tbody></table></div>")
    return (
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>bGlint · 运动复核</title><style>body{color:#eaeff0;background:#101618;max-width:1120px;margin:5vh auto;padding:16px;font:15px/1.6 system-ui}h1{font-size:32px}h2{margin-top:38px;font-size:19px}div{overflow:auto}table{width:100%;min-width:810px;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{text-align:left;padding:12px;background:#1c2529;border-bottom:1px solid #36474e}small,th,p{color:#adbfc4}.pass,code{color:#c6ed87}a{color:#81dbd6;text-underline-offset:4px}h2{overflow-wrap:anywhere}section{border-left:4px solid #c6ed87;padding:16px 20px;margin:28px 0;background:#1c2529}.exceeded{color:#ff9e62}.inconclusive{color:#ffdc73}</style>
<main><h1>bGlint　运动复核</h1><p>常规单层 → 径向　·　下行是误差差值和相对变化。零基准不显示比例。最差位置按绝对增量选取。</p>
<p>每项显示首轮。结论要求重复测量一致，任一整条轨迹的高光或帧间误差上升超过 1% 即标记。单次未超限仅适用于该轨迹。</p>"""
        + (
            "<strong>已生成 release</strong>"
            if report["published"]
            else "<strong>未生成发布目录</strong>"
        )
        + review_report.summary(report)
        + review_report.comparison_table(report)
        + "".join(body)
        + "</main></html>"
    )


def load_cache(previous):
    if not previous:
        return {}
    try:
        old = json.loads((previous / "report.json").read_bytes())
        if old["schema"] == VERSION:
            return {
                c["key"]: c for j in old["jobs"] for c in j["checks"] if c.get("key")
            }
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        pass
    return {}


def snapshot(path):
    """Read a 2.6+ review without trusting stored verdicts or cached digests."""
    if not path:
        return None
    doc = json.loads((path / "report.json" if path.is_dir() else path).read_bytes())
    require(doc["schema"] == VERSION and doc["jobs"], "Expected a verification report")
    require(
        type(doc["published"]) is bool and doc["policy"] in ("block", "report"),
        "Invalid policy",
    )
    tracks = protocol(dict(schema="bglint-motion-1", tracks=doc["tracks"]))
    names = set()
    settings = doc["backend"]
    require(
        type(settings["repeats"]) is int and 2 <= settings["repeats"] <= 8,
        "Invalid repeats",
    )
    for job in doc["jobs"]:
        name = job["name"]
        require(
            re.fullmatch(NAME, name) and name.lower() not in names,
            "Invalid or duplicate material",
        )
        names.add(name.lower())
        binding = job["binding"]
        require(type(job["manual_single"]) is bool, "Invalid manual selection")
        if binding is not None:
            require(binding["guarded"] in (SINGLE, RADIAL), "Invalid original layout")
        layout = (
            (SINGLE if job["manual_single"] else binding["guarded"])
            if binding
            else None
        )
        require(
            job["layout"] == layout
            and job["decoder"] == review_report.DECODERS[layout],
            "Inconsistent published layout",
        )
        statuses = set()
        for c, t in zip(job["checks"], tracks, strict=True):
            require(c["track"] == t["name"], "Track mismatch")
            if binding is not None:
                require(
                    c["key"] == digest([settings, binding, t])
                    and c["sha256"] == digest(c["runs"]),
                    "Damaged historical check",
                )
            else:
                require(not c["runs"], "Unbound evidence")
            result, _ = assess(c["runs"], t, settings["repeats"])
            require(result == c["status"], "Damaged historical status")
            statuses.add(result)
        status = next(v for v in ("inconclusive", "exceeded", "pass") if v in statuses)
        require(status == job["status"], "Damaged historical verdict")
        if doc["published"]:
            require(
                doc["policy"] == "block"
                and layout
                and not review_report.decision(job)["blocked_by"],
                "Inconsistent historical publication",
            )
            suffix = ".ktx2" if layout == binding["guarded"] else "-second.ktx2"
            require(
                job["texture"] == binding["outputs"][name + suffix],
                "Invalid published texture",
            )
    return doc


def write_review(doc, folder):
    (folder / "report.json").write_text(
        json.dumps(doc, indent=2, allow_nan=False) + "\n"
    )
    (folder / "report.html").write_text(table(doc), encoding="utf-8")
    (folder / "motion.json").write_text(
        json.dumps(dict(schema="bglint-motion-1", tracks=doc["tracks"]), indent=2)
        + "\n"
    )


def summarize(args):
    require(not os.path.lexists(args.out), "Choose a new report directory")
    doc = snapshot(args.batch)
    original_publication = doc["published"]
    review_report.annotate(doc)
    review_report.changes(doc, snapshot(args.baseline))
    doc["source_published"] = original_publication
    doc["published"] = False
    doc["offline_summary"] = True
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".summary-") as tmp:
        folder = Path(tmp) / "result"
        folder.mkdir()
        write_review(doc, folder)
        require(not os.path.lexists(args.out), "Output exists")
        folder.rename(args.out)
    print(json.dumps(doc["summary"]))
    return 0


def run(args):
    from playwright.sync_api import Error, sync_playwright

    baseline = snapshot(args.baseline)
    args.browser_error = Error
    require(not os.path.lexists(args.out), "Choose a new report directory")
    require(2 <= args.repeats <= 8, "Expected 2 to 8 repeats")
    tracks = protocol(json.loads(args.paths.read_bytes()))
    raw = json.loads((args.batch / "report.json").read_bytes())
    require(raw["schema"] == 1 and raw["jobs"], "Expected a paired bGlint batch")
    names = [j["name"] for j in raw["jobs"]]
    require(
        all(re.fullmatch(NAME, n) for n in names)
        and len({n.lower() for n in names}) == len(names),
        "Invalid batch names",
    )
    require(set(args.single) <= set(names) | {"*"}, "Unknown manual fallback")
    cache = load_cache(args.previous)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=args.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"]
            if args.software
            else [],
        )
        page = browser.new_page(offline=True, viewport={"width": 1420, "height": 1200})
        studio = args.html.read_bytes()
        page.set_content(studio.decode("utf-8"))
        page.locator("#one").click()
        backend = {
            "cli": raw["cli_sha256"],
            "validator": digest_file(Path(__file__)),
            "studio": hashlib.sha256(studio).hexdigest(),
            "shader": digest(page.locator("#glint-glsl").text_content()),
            "browser": browser.version,
            "software_requested": args.software,
            "repeats": args.repeats,
            "api": "WebGL2",
        }
        report = {
            "schema": VERSION,
            "policy": args.policy,
            "backend": backend,
            "tracks": tracks,
            "jobs": [],
        }
        exports = []
        initialized = False
        for job in raw["jobs"]:
            name = job["name"]
            manual = name in args.single or "*" in args.single
            try:
                binding, checks, paths = review(
                    page, backend, args, job, tracks, cache, initialized
                )
                initialized = True
            except (
                ValueError,
                KeyError,
                OSError,
                TypeError,
                struct.error,
                Error,
            ) as exc:
                initialized = False
                binding, paths = None, {}
                checks = [
                    {
                        "track": t["name"],
                        "runs": [],
                        "status": "inconclusive",
                        "reason": str(exc).splitlines()[0],
                        "reused": False,
                    }
                    for t in tracks
                ]
                page.evaluate("el('pairInput')?.remove()")
                close_pair(page)
            statuses = {c["status"] for c in checks}
            status = next(
                v for v in ("inconclusive", "exceeded", "pass") if v in statuses
            )
            layout = (SINGLE if manual else binding["guarded"]) if paths else None
            decoder = {SINGLE: "glintSingle", RADIAL: "glintRadial"}.get(layout)
            record = {
                "name": name,
                "binding": binding,
                "checks": checks,
                "status": status,
                "manual_single": manual,
                "layout": layout,
                "decoder": decoder,
            }
            if paths and (manual or status == "pass"):
                path = paths[layout]
                record["texture"] = job["outputs"][path.name]
                exports.append((path, record))
            report["jobs"].append(record)
            print(name, status, flush=True)
        browser.close()
    publish = args.policy == "block" and len(exports) == len(names)
    report["published"] = publish
    review_report.annotate(report)
    review_report.changes(report, baseline)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent, prefix=".review-") as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        if publish:
            release = stage / "release"
            release.mkdir()
            manifest = {}
            for path, r in exports:
                target = release / (r["name"] + ".ktx2")
                shutil.copyfile(path, target)
                require(
                    content(target) == r["texture"], "Texture changed during validation"
                )
                manifest[target.name] = {
                    k: r[k] for k in ("decoder", "layout", "texture", "manual_single")
                }
            (release / "layouts.json").write_text(json.dumps(manifest, indent=2) + "\n")
        write_review(report, stage)
        require(not os.path.lexists(args.out), "Output exists")
        stage.rename(args.out)
    return 2 if args.policy == "block" and not publish else 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", type=Path)
    p.add_argument("--html", type=Path)
    p.add_argument("--paths", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--baseline",
        type=Path,
        help="Explicit comparison report or directory, independent of --previous",
    )
    p.add_argument(
        "--summarize",
        action="store_true",
        help="Read the positional verification report offline and never publish",
    )
    p.add_argument(
        "--previous", type=Path, help="Previous verification, not a bake folder"
    )
    p.add_argument("--chromium")
    p.add_argument(
        "--software", action="store_true", help="Explicit SwiftShader control"
    )
    p.add_argument("--policy", choices=["report", "block"], default="report")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument(
        "--single",
        action="append",
        default=[],
        help="Select the conventional file for this entire material, or '*' for all",
    )
    try:
        args = p.parse_args()
        if args.summarize:
            if (
                args.policy != "report"
                or args.single
                or args.previous
                or args.html
                or args.paths
                or args.software
                or args.chromium
            ):
                p.error("Offline summaries accept only a report, --baseline and --out")
            return summarize(args)
        if not args.html or not args.paths:
            p.error("Rendering requires --paths and --html")
        return run(args)
    except (
        ImportError,
        KeyError,
        TypeError,
        OSError,
        ValueError,
        AttributeError,
        IndexError,
        ArithmeticError,
    ) as e:
        p.exit(1, f"bglint_verify: {e}\n")


if __name__ == "__main__":
    sys.exit(main())
