"""Stage hash-checked motion controls and optionally bake the two layouts in one pass."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import urlopen

from device_matrix import MATERIALS

ROOT = Path(__file__).resolve().parents[1]


def items(suite):
    def catalog(name):
        return {
            p: (h, url)
            for p, h, url in (
                line.split()
                for line in (ROOT / "bench" / name).read_text().splitlines()
            )
        }

    if suite == "controls":
        for name, manifest, *_ in MATERIALS:
            yield name, catalog(manifest)
    else:
        files = catalog("validation26.txt" if suite == "new" else "validation21.txt")
        for file in files:
            if file.endswith("_nor_gl.png"):
                yield file[:-11], files


def prepare(folder, suite, download):
    jobs = []
    for name, files in items(suite):
        job = {"name": name, "method": "guarded", "comparison": True}
        for kind, suffix in (("normal", "_nor_gl.png"), ("roughness", "_Rough.png")):
            path = folder / (name + suffix)
            digest, url = files[path.name]
            if download and not path.exists():
                with urlopen(url, timeout=90) as response:
                    data = response.read()
                if sha256(data).hexdigest() != digest:
                    raise ValueError("Download differs from manifest: " + path.name)
                with path.open("xb") as out:
                    out.write(data)
            if sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("Wrong content: " + path.name)
            job[kind] = path.name
        jobs.append(job)
    return {"schema": 1, "jobs": jobs}


def bake(args, manifest):
    folder = args.bakes
    folder.mkdir(parents=True)
    subprocess.run(
        [
            sys.executable,
            ROOT / "tools/bglint_batch.py",
            manifest,
            "--out",
            folder / "pairs",
            "--cli",
            args.cli,
            "--threads",
            str(args.threads),
            "--jobs",
            str(args.jobs),
        ],
        check=True,
    )
    paired = folder / "pairs"
    for job in json.loads((paired / "report.json").read_bytes())["jobs"]:
        name = job["name"]
        target = folder / name
        target.mkdir()
        d = job["bake"]
        (target / "guarded.json").write_text(json.dumps(d, indent=2) + "\n")
        radial = d["inspection"]["use_radial"]
        for mode in ("auto", "radial"):
            suffix = ".ktx2" if (mode == "radial") == radial else "-second.ktx2"
            source = paired / (name + suffix)
            if (
                sha256(source.read_bytes()).hexdigest()
                != job["outputs"][source.name]["sha256"]
            ):
                raise ValueError("Changed paired output")
            shutil.copyfile(source, target / (mode + ".ktx2"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite", choices=("controls", "old", "new"))
    p.add_argument("inputs", type=Path)
    p.add_argument("manifest", type=Path, help="New JSON file beside the PNGs")
    p.add_argument(
        "--download",
        action="store_true",
        help="Download missing CC0 pairs by their pinned URLs",
    )
    p.add_argument("--cli", type=Path)
    p.add_argument("--bakes", type=Path)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--jobs", type=int, default=1)
    args = p.parse_args()
    if args.manifest.parent.resolve() != args.inputs.resolve() or bool(
        args.cli
    ) != bool(args.bakes):
        p.error(
            "Keep the manifest beside the textures and supply --cli and --bakes together"
        )
    args.inputs.mkdir(parents=True, exist_ok=True)
    result = prepare(args.inputs, args.suite, args.download)
    with args.manifest.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print("Validated", len(result["jobs"]), "pairs")
    if args.cli:
        bake(args, args.manifest)
