"""Bake a manifest to a new directory, reusing verified entries from a local cache."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile

MIB = 1024 * 1024
KEY_VERSION = 1
CHOICES = {
    "method": "box vmf fit refine joint auto dual directional radial guarded ellipse".split(),
    "format": ["rgba8", "bc7", "bc5-bc7"],
    "address": ["repeat", "clamp"],
    "channel": list("rgba")
}
FLAGS = {"comparison", "flip_y", "feedback", "perceptual", "legacy", "no_joint"}
LIMITS = {"max_layers": (1, 2), "padding": (0, 32), "atlas_taps": (1, 16)}
INPUTS = ("normal", "roughness", "islands")


def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(MIB), b""):
            h.update(chunk)
    return h.hexdigest()


def content(path):
    return {"bytes": path.stat().st_size, "sha256": digest_file(path)}


def source(path):
    with path.open("rb") as f:
        header = f.read(24)
    if len(header) != 24 or not header.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
        raise ValueError(f"Expected PNG input: {path}")
    w, h = struct.unpack(">II", header[16:])
    if not (0 < w*h <= 8192**2):
        raise ValueError(f"Invalid image dimensions: {path}")
    return (w, h), content(path)


def options(job):
    opts = {}
    for k, v in job.items():
        if k in INPUTS or k == "name":
            continue
        if k in FLAGS and type(v) is bool:
            if v:
                opts[k] = v
        elif k in LIMITS and type(v) is int and LIMITS[k][0] <= v <= LIMITS[k][1]:
            opts[k] = v
        elif k in CHOICES and v in CHOICES[k]:
            opts[k] = v
        else:
            raise ValueError(f"Invalid option {k} for {job['name']}")
    opts.setdefault("method", "fit")
    opts.setdefault("format", "rgba8")
    return opts


def prepare(args, cli_hash):
    data = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    if (not isinstance(data, dict) or set(data) != {"schema", "jobs"} or
            type(data["schema"]) is not int or data["schema"] != 1 or
            not isinstance(data["jobs"], list) or not data["jobs"]):
        raise ValueError("Expected schema 1 and a non-empty jobs array")
    names, files, groups, order = set(), {}, {}, []
    for job in data["jobs"]:
        if not isinstance(job, dict) or not {"normal", "roughness", "name"} <= job.keys():
            raise ValueError("Each job requires name, normal and roughness")
        name = job["name"]
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", name)
                or re.fullmatch(r"(?i)con|prn|aux|nul|com[0-9]|lpt[0-9]", name)):
            raise ValueError(f"Invalid output name {name}")
        opts = options(job)
        outputs = [name + ".ktx2"]
        if opts.get("comparison") and (opts["method"] != "guarded" or opts["format"] != "rgba8"):
            raise ValueError("comparison requires guarded RGBA8")
        if opts["format"] == "bc5-bc7" or opts.get("comparison"):
            outputs.append(name + "-second.ktx2")
        for file in outputs:
            if file.lower() in names:
                raise ValueError(f"Output collision: {file}")
            names.add(file.lower())
        paths, inputs, sizes = {}, {}, set()
        for field in INPUTS:
            if field not in job:
                continue
            if not isinstance(job[field], str) or not job[field]:
                raise ValueError(f"Expected a path for {field}")
            path = (args.manifest.parent / job[field]).resolve()
            if path not in files:
                files[path] = source(path)
            dims, inputs[field] = files[path]
            paths[field] = path
            sizes.add(dims)
        if len(sizes) != 1:
            raise ValueError(f"Mismatched input dimensions for {name}")
        w, h = sizes.pop()
        simple = (opts["method"] in ("box", "fit", "vmf") and
                  opts["format"] == "rgba8" and "islands" not in paths)
        estimate = 32 + (w*h*(48 if simple else 192) +
                         2*sum(x["bytes"] for x in inputs.values()) + MIB-1)//MIB
        if estimate > args.memory_mib:
            raise ValueError(f"{name} requires an estimated {estimate} MiB, over budget")
        identity = dict(version=KEY_VERSION, cli=cli_hash, options=opts, inputs=inputs)
        key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        entry = groups.setdefault(key, dict(paths=paths, opts=opts, cost=estimate, key=key,
                                            inputs=inputs, targets=[]))
        entry["targets"].append((name, outputs))
        order.append(name)
    return groups, order


def restore(path, targets, key):
    try:
        with zipfile.ZipFile(path) as archive:
            if archive.namelist() != ["metadata"] + [str(i) for i in range(len(targets))]:
                raise ValueError("Bad cache entry")
            if archive.getinfo("metadata").file_size > MIB:
                raise ValueError("Oversized metadata")
            meta = json.loads(archive.read("metadata"))
            if (meta["key"] != key or len(meta["files"]) != len(targets)
                    or not isinstance(meta["bake"], dict)):
                raise ValueError("Stale entry")
            for i, target in enumerate(targets):
                info = archive.getinfo(str(i))
                if info.compress_type != zipfile.ZIP_STORED or info.file_size != meta["files"][i]["bytes"]:
                    raise ValueError("Unexpected size")
                with archive.open(info) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, MIB)
                if content(target) != meta["files"][i]:
                    raise ValueError("Corrupt cache entry")
            return meta
    except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError, EOFError, zipfile.BadZipFile):
        for target in targets:
            target.unlink(missing_ok=True)
        return None


def save(path, targets, meta):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
    try:
        with zipfile.ZipFile(name, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("metadata", json.dumps(meta))
            for i, target in enumerate(targets):
                archive.write(target, str(i))
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def read_previous(folder, binary):
    if not folder:
        return {}
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    if (not isinstance(report, dict) or report.get("schema") != 1
            or not isinstance(report.get("jobs"), list)):
        raise ValueError("Expected a previous bGlint batch report")
    if report.get("cli_sha256") != binary:
        return {}
    by_key = {}
    for entry in report["jobs"]:
        if isinstance(entry, dict) and isinstance(entry.get("key"), str):
            by_key.setdefault(entry["key"], []).append(entry)
    return by_key


def previous_files(args, entry, targets):
    for old in args.index.get(entry["key"], []):
        try:
            if (old["inputs"] != entry["inputs"] or old["options"] != entry["opts"]
                    or not isinstance(old["bake"], dict)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", old["name"])):
                continue
            # Derive file names ourselves. Never follow paths supplied by the report.
            names = [old["name"] + suffix for suffix in (".ktx2", "-second.ktx2")[:len(targets)]]
            files = [old["outputs"][n] for n in names]
            for name, target, record in zip(names, targets, files):
                src = args.previous / name
                if not src.is_file() or src.is_symlink() or src.stat().st_size != record["bytes"]:
                    raise ValueError("Missing previous output")
                shutil.copyfile(src, target)
                if content(target) != record:
                    raise ValueError("Stale previous output")
            return dict(key=entry["key"], bake=old["bake"], files=files)
        except (OSError, ValueError, TypeError, KeyError):
            for target in targets:
                target.unlink(missing_ok=True)
    return None


def trim_cache(folder, limit):
    # Count and remove only identifiable bGlint entries. An interrupted write
    # or an unrelated ZIP in the same directory is never a pruning candidate.
    entries = []
    for path in folder.glob("*.zip"):
        if path.is_symlink() or not re.fullmatch("[a-f0-9]{64}", path.stem):
            continue
        try:
            with zipfile.ZipFile(path) as z:
                if z.getinfo("metadata").file_size > MIB:
                    continue
                meta = json.loads(z.read("metadata"))
                if (meta["key"] != path.stem or not isinstance(meta["bake"], dict)
                        or z.namelist() != ["metadata"] + [str(i) for i in range(len(meta["files"]))]):
                    continue
            stat = path.stat()
            entries.append((stat.st_mtime_ns, path, stat.st_size))
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, EOFError, zipfile.BadZipFile):
            continue
    total = sum(size for _, _, size in entries)
    evicted = 0
    for timestamp, path, size in sorted(entries):
        if total <= limit * MIB:
            break
        try:
            if path.stat().st_mtime_ns != timestamp:
                continue
            path.unlink()
            total -= size
            evicted += 1
        except FileNotFoundError:
            continue
    return dict(limit_mib=limit, evicted=evicted, remaining_bytes=total)


def bake(args, folder, entry):
    start = time.monotonic()
    key, paths, opts = entry["key"], entry["paths"], entry["opts"]
    first, outputs = entry["targets"][0]
    targets = [folder / x for x in outputs]
    cached = args.cache / (key + ".zip") if args.cache else None
    meta = previous_files(args, entry, targets)
    origin = "previous"
    if meta is None and cached:
        meta = restore(cached, targets, key)
        if meta:
            origin = "cache"
            if args.cache_mib is not None:
                cached.touch(exist_ok=True)
    if meta is None:
        origin = "bake"
        cmd = [args.cli, paths["normal"], paths["roughness"], "--json", "--threads",
               str(args.threads), "-o", targets[0]]
        for k, v in sorted(opts.items()):
            if k == "comparison":
                continue
            cmd.append("--" + k.replace("_", "-"))
            if k not in FLAGS:
                cmd.append(str(v))
        if "islands" in paths:
            cmd.extend(["--islands", paths["islands"]])
        if len(targets) == 2:
            cmd.extend(["--comparison-output" if opts.get("comparison") else "--roughness-output", targets[1]])
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode:
            raise ValueError(f"{first}: {result.stderr.decode(errors='replace').strip()}")
        if any(content(path) != entry["inputs"][k] for k, path in paths.items()):
            raise ValueError(f"Input changed while baking {first}")
        meta = dict(key=key, bake=json.loads(result.stdout), files=[content(p) for p in targets])
        if cached:
            save(cached, targets, meta)
    records = {}
    for name, files in entry["targets"]:
        if name != first:
            for src, dst in zip(targets, files):
                shutil.copyfile(src, folder / dst)
        records[name] = dict(name=name, key=key, options=opts, inputs=entry["inputs"],
                             estimated_mib=entry["cost"], bake=meta["bake"],
                             source=("reuse" if name != first else origin),
                             outputs=dict(zip(files, meta["files"])))
    records[first]["wall_ms"] = round(1000*(time.monotonic()-start), 2)
    return records


def run(args):
    start = time.monotonic()
    if not (1 <= args.jobs <= 64 and 1 <= args.threads <= 64 and args.memory_mib > 0):
        raise ValueError("jobs and threads must be in 1..64, memory budget must be positive")
    if args.out.exists() or args.out.is_symlink():
        raise ValueError("Choose a new output directory")
    if args.cache and (args.cache == args.out or args.out in args.cache.parents):
        raise ValueError("The cache cannot be inside the output directory")
    if args.cache_mib is not None and (not args.cache or args.cache_mib < 0):
        raise ValueError("--cache-mib needs --cache and a non-negative size")
    cli_hash = digest_file(args.cli)
    args.index = read_previous(args.previous, cli_hash)
    groups, order = prepare(args, cli_hash)
    if args.cache:
        args.cache.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=args.out.parent, prefix=".bglint-"))
    try:
        running, records = {}, {}
        used = peak = 0
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for item in groups.values():
                while len(running) == args.jobs or used + item["cost"] > args.memory_mib:
                    for task in wait(running, return_when=FIRST_COMPLETED).done:
                        used -= running.pop(task)
                        records.update(task.result())
                running[pool.submit(bake, args, folder, item)] = item["cost"]
                used += item["cost"]
                peak = max(used, peak)
            for task in running:
                records.update(task.result())
        if digest_file(args.cli) != cli_hash:
            raise ValueError("CLI changed while baking")
        stats = trim_cache(args.cache, args.cache_mib) if args.cache_mib is not None else None
        report = dict(schema=1, cli_sha256=cli_hash, threads=args.threads, workers=args.jobs,
                      budget_mib=args.memory_mib, estimated_peak_mib=peak,
                      wall_ms=round(1000*(time.monotonic()-start), 2),
                      jobs=[records[n] for n in order])
        if stats is not None:
            report["cache"] = stats
        (folder/"report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
        if args.out.exists() or args.out.is_symlink():
            raise ValueError("Output directory already exists")
        folder.rename(args.out)
        print(f"{len(order)} jobs, {len(groups)} unique, {report['wall_ms']} ms")
    finally:
        if folder.exists():
            shutil.rmtree(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--cli", type=Path, default=Path(__file__).with_name(
        "bglint.exe" if os.name == "nt" else "bglint"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--previous", type=Path, help="reuse verified files from a previous batch directory")
    parser.add_argument("--cache-mib", type=int, help="prune oldest bGlint entries after a successful batch")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--memory-mib", type=int, default=2048)
    args = parser.parse_args()
    args.out = args.out.absolute()
    args.cli = args.cli.resolve()
    if args.cache:
        args.cache = args.cache.resolve()
    try:
        run(args)
    except (ValueError, OSError, zipfile.LargeZipFile) as error:
        parser.exit(1, f"bglint_batch: {error}\n")


if __name__ == "__main__":
    main()
