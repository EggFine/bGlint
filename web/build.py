"""Build an offline HTML application with a pinned native bGlint CLI and WASI SDK."""
import argparse
import base64
import csv
import hashlib
import json
import html as markup
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from validation import render as validation_report
from motion_report import render as motion_report
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def png(w, size, fn):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag+data)))
    header = struct.pack(">2I5B", w, w, 8, 2 if size == 3 else 0, 0, 0, 0)
    data = bytearray()
    for y in range(w):
        data.append(0)
        for x in range(w):
            data.extend(fn(x, y))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(bytes(data), 9)) + chunk(b"IEND", b""))


def tile(gloss=False):
    size = 256

    def pixel(x, y):
        u = (x+.5)*2/size-1
        v = (y+.5)*2/size-1
        if gloss:
            a, b = .18*(u+.25*math.sin(4*v+u)), .18*v
        else:
            ripple = .13*math.sin(3*v+u)+.032*math.sin(8*u+4*v)
            a = .42*u + ripple + (.16 if x % 2 else -.16)
            b = .048*v + .035*math.cos(4*v-2*u)
        inv = 1/math.sqrt(1+a*a+b*b)
        return [round(127.5*(1+i*inv)) for i in (a, b, 1)]

    def rough(x, y):
        if gloss:
            return [28 if (x+y) % 2 else 86]
        return [round(65+8*math.cos(.05*x+.03*y)+3*math.sin(.23*x))]

    return png(size, 3, pixel), png(size, 1, rough)


def b64(data):
    return base64.b64encode(data).decode("ascii")


def compile_wasm(sdk, png_root, version, out):
    sources = ["src/bake.cpp", "src/inspect.cpp", "src/anisotropic.cpp", "src/dual.cpp", "src/compress.cpp", "src/blocks.cpp", "src/adaptive.cpp", "src/refine.cpp", "src/directional.cpp",
               "cli/png.cpp", "cli/ktx2.cpp", "web/bridge.cpp"]
    subprocess.run([sdk.resolve() / "bin/clang++", "-std=c++23", "-O3", "-fwasm-exceptions", "-mllvm", "-wasm-use-legacy-eh=false",
                    "-mexec-model=reactor", "-DBGLINT_SERIAL", "-DBGLINT_MEMORY_ONLY",
                    "-DLODEPNG_NO_COMPILE_ENCODER", "-DLODEPNG_NO_COMPILE_DISK",
                    f'-DBGLINT_VERSION="{version}"', "-Iinclude", "-Icli", "-I"+str(png_root),
                    *sources, png_root / "lodepng.cpp",
                    "-Wl,--strip-all,-z,stack-size=1048576,--max-memory=805306368",
                    "-lunwind", "-o", out], cwd=ROOT, check=True)


def benchmark():
    # Flatten the two CSVs into a single offline table in the export order.
    def rows(name, version="v05"):
        with (ROOT / "docs" / version / (name+".csv")).open(newline="") as f:
            return list(csv.DictReader(f))
    methods = ("fit", "refine", "dual", "joint")
    data = {}
    for r in rows("choices"):
        record = data.setdefault(r["material"], {"name": r["material"],
                                 "validation": r["suite"] == "blind",
                                 "bytes": [None]*len(methods), "tracks": {}})
        if r["method"] in methods:
            record["bytes"][methods.index(r["method"])] = int(r["bytes"])
        else:
            record[r["method"]] = r["selected"]
    for r in rows("cameras"):
        scores = data[r["material"]]["tracks"].setdefault(r["track"], [None]*len(methods))
        scores[methods.index(r["method"])] = [float(r["log_rmse"]), float(r["delta_log_rmse"])]
    for r in rows("choices", ""):
        if r["method"] in ("one", "auto"):
            data[r["material"]]["old_" + r["method"]] = r["selected"]
    for r in rows("cameras", ""):
        # Old scores can be replayed exactly using the unchanged KTX2 payloads.
        key = methods.index(r["method"])
        if data[r["material"]]["tracks"][r["track"]][key] != [
                float(r["log_rmse"]), float(r["delta_log_rmse"])]:
            raise ValueError(f"Camera result changed for {r['material']}")
    return list(data.values())


def build(args, tmp):
    version = re.search(r"project\(bGlint VERSION (\S+)", (ROOT / "CMakeLists.txt").read_text())[1]
    tool = args.cli.resolve()
    # The old CLI has the same version number but different writer metadata.
    if (subprocess.check_output([tool, "--version"], text=True).strip() != version or
            not subprocess.check_output([tool, "--help"], text=True).startswith("bGlint v")):
        raise ValueError("Use the matching native bGlint version")
    binary = tmp / "glint.wasm"
    compile_wasm(args.sdk, args.png.resolve(), version, binary)
    preset = tile()
    normal, rough = tmp / "normal.png", tmp / "roughness.png"
    normal.write_bytes(preset[0])
    rough.write_bytes(preset[1])
    baked = []
    for mode in ("fit", "refine", "dual", "joint", "box", "vmf", "directional", "radial", "ellipse"):
        path = tmp / (mode + ".ktx2")
        command = [tool, normal, rough, "--method", mode, "-o", path]
        if mode == "radial":
            audit = json.loads(subprocess.check_output([*command, "--json"]))["audit"]
        else:
            subprocess.run(command, check=True)
        baked.append(b64(path.read_bytes()))
    selected = tmp / "auto.ktx2"
    report = json.loads(subprocess.check_output(
        [tool, normal, rough, "--method", "auto", "--json", "-o", selected]))["assessment"]
    report["radial_audit"] = audit
    report["inspection"] = json.loads(subprocess.check_output(
        [tool, normal, rough, "--method", "guarded", "--json", "-o", tmp/"guarded.ktx2"]))["inspection"]
    if selected.read_bytes() != (tmp / (report["selected"] + ".ktx2")).read_bytes():
        raise ValueError("Automatic output differs from chosen preset")
    waves = [(ROOT / "examples" / (file+".png")).read_bytes() for file in ("normal", "roughness")]
    manifest = {name: digest for name, digest, _ in
                (row.split() for row in (ROOT / "bench/unseen.txt").read_text().splitlines())}
    rocks = []
    for name in ("rocks_ground_01_nor_gl.png", "rocks_ground_01_Rough.png"):
        raw = (ROOT / "examples" / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest[name]:
            raise ValueError(f"Unexpected Poly Haven input: {name}")
        rocks.append(raw)
    bottle = (ROOT / "examples/WaterBottle.bin").read_bytes()
    if hashlib.sha256(bottle).hexdigest() != "e4921f2d0c0a03cf65286bd195f3688d4f99d7b6a58f25935e70d516d744156e":
        raise ValueError("Unexpected Water Bottle buffer layout")
    bundle = {"motion": motion_report(), "validation": validation_report(), "version": version, "bottle": b64(bottle), "benchmark": benchmark(), "png": [[b64(a), b64(b)] for a, b in [preset, tile(True), waves, rocks]],
              "baked": baked, "assessment": report, "wasm": b64(binary.read_bytes())}
    html = (HERE / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "diagnosis.js", "worker.js", "preview.js", "app.js", "results.js", "shader.js", "compression.js", "timing.js", "motion.js", "scene.js", "scene.html", "scene.css", "mesh.js"):
        html = html.replace("@@"+name+"@@", (HERE / name).read_text(encoding="utf-8"))
    html = html.replace("@@bglint.glsl@@", (ROOT / "shaders/bglint.glsl").read_text(encoding="utf-8"))
    notice = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8").split("```text")[1].split("```")[0]
    notice += "\n\n" + (HERE / "NOTICES.md").read_text(encoding="utf-8")
    html = html.replace("@@notice@@", markup.escape(notice)).replace("@@version@@", version)
    html = html.replace("@@assets@@", json.dumps(bundle, separators=(",", ":")).replace("</", "<\\/"))
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(html, encoding="utf-8")
    print("Wrote", args.out, args.out.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--png", type=Path, required=True)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    with tempfile.TemporaryDirectory() as folder:
        build(parser.parse_args(), Path(folder))
