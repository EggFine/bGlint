"""Build an offline HTML application with a pinned native GlintBake CLI and WASI SDK."""
import argparse
import base64
import json
import html as markup
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile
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
            a, b = .32*u+.08*math.sin(4*v+u), .28*v
        else:
            ripple = .13*math.sin(3*v+u)+.032*math.sin(8*u+4*v)
            a = .42*u + ripple + (.16 if x % 2 else -.16)
            b = .048*v + .035*math.cos(4*v-2*u)
        inv = 1/math.sqrt(1+a*a+b*b)
        return [round(127.5*(1+i*inv)) for i in (a, b, 1)]

    def rough(x, y):
        if gloss:
            return [46 if (x+y) % 2 else 158]
        return [round(65+8*math.cos(.05*x+.03*y)+3*math.sin(.23*x))]

    return png(size, 3, pixel), png(size, 1, rough)


def b64(data):
    return base64.b64encode(data).decode("ascii")


def compile_wasm(sdk, png_root, version, out):
    sources = ["src/bake.cpp", "src/dual.cpp", "cli/png.cpp", "cli/ktx2.cpp", "web/bridge.cpp"]
    subprocess.run([sdk.resolve() / "bin/clang++", "-std=c++23", "-O3", "-fwasm-exceptions", "-mllvm", "-wasm-use-legacy-eh=false",
                    "-mexec-model=reactor", "-DGLINTBAKE_SERIAL", "-DGLINTBAKE_MEMORY_ONLY",
                    "-DLODEPNG_NO_COMPILE_ENCODER", "-DLODEPNG_NO_COMPILE_DISK",
                    f'-DGLINTBAKE_VERSION="{version}"', "-Iinclude", "-Icli", "-I"+str(png_root),
                    *sources, png_root / "lodepng.cpp",
                    "-Wl,--strip-all,-z,stack-size=1048576,--max-memory=805306368",
                    "-lunwind", "-o", out], cwd=ROOT, check=True)


def build(args, tmp):
    version = re.search(r"project\(GlintBake VERSION (\S+)", (ROOT / "CMakeLists.txt").read_text())[1]
    tool = args.cli.resolve()
    if subprocess.check_output([tool, "--version"], text=True).strip() != version:
        raise ValueError("Use the matching native GlintBake version")
    binary = tmp / "glint.wasm"
    compile_wasm(args.sdk, args.png.resolve(), version, binary)
    preset = tile()
    normal, rough = tmp / "normal.png", tmp / "roughness.png"
    normal.write_bytes(preset[0])
    rough.write_bytes(preset[1])
    baked = []
    for mode in ("fit", "dual"):
        path = tmp / (mode + ".ktx2")
        subprocess.run([tool, normal, rough, "--method", mode, "-o", path], check=True)
        baked.append(b64(path.read_bytes()))
    waves = [(ROOT / "examples" / (file+".png")).read_bytes() for file in ("normal", "roughness")]
    bundle = {"png": [[b64(a), b64(b)] for a, b in [preset, tile(True), waves]],
              "baked": baked, "wasm": b64(binary.read_bytes())}
    html = (HERE / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "worker.js", "preview.js", "app.js"):
        html = html.replace("@@"+name+"@@", (HERE / name).read_text(encoding="utf-8"))
    notice = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8").split("```text")[1].split("```")[0]
    notice += "\n\n" + (HERE / "NOTICES.md").read_text(encoding="utf-8")
    html = html.replace("@@notice@@", markup.escape(notice)).replace("@@version@@", version)
    html = html.replace("@@assets@@", json.dumps(bundle, separators=(",", ":")))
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
