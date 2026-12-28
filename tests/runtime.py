"""Read back all RGBA bytes after upload, exercise real shaders and reject malformed files."""

import argparse
import csv
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib
import sys
import re
from playwright.sync_api import sync_playwright

CHECK = r"""async () => {
    const file=el("open").files[0];
    const buf=await file.arrayBuffer();
    display(buf,file.name);
    const {info,texture,target}=current;
    // Mutation checks touch copies only, never the user's source.
    for (const i of [0,12,32,40,48,80,84,88,96,new DataView(buf).getUint32(48,true)+14,
                     new DataView(buf).getUint32(56,true)+5]){
        const a=new Uint8Array(buf), b=a[i];
        a[i]^=128;
        let accepted=false;
        try{ GlintRuntime.parse(buf);accepted=true; }catch{}
        a[i]=b;
        if(accepted)throw Error("Accepted invalid byte "+i);
    }
    const fb=gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER,fb);
    let bytes=0;
    for(const [i,m] of info.chain.entries()){
        const pixels=new Uint8Array(m.w*m.h*4);
        for(let j=0;j<info.layers;j++){
            if(info.layers===2)gl.framebufferTextureLayer(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,texture,i,j);
            else gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,target,texture,i);
            if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error("Framebuffer "+i);
            gl.readPixels(0,0,m.w,m.h,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
            const begin=j*pixels.length;
            for(let k=0;k<pixels.length;k++)if(pixels[k]!==m.data[begin+k])throw Error("Layer or channel mismatch "+i);
            bytes+=pixels.length;
        }
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.deleteFramebuffer(fb);
    if(gl.getTexParameter(target,gl.TEXTURE_MAX_LEVEL)!==info.last)throw Error("LOD clamp");
    canvas.width=canvas.height=1;
    el("lod").value=info.last;draw();
    const pixel=new Uint8Array(4);
    gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
    if(gl.getError()||pixel[3]!==255)throw Error("Lighting pass failed");
    return [info.mode,info.layers,info.last+1,bytes];
}"""


def png(path, channel):
    def chunk(tag, content):
        return (
            struct.pack(">I", len(content))
            + tag
            + content
            + struct.pack(">I", zlib.crc32(tag + content))
        )

    row = b"".join(
        bytes(
            [
                (128, 128, 255, 255),
                (30 if x < 128 else 210, 0, 0, 255),
                (1 if x < 64 else 2 if x >= 192 else 0, 0, 0, 255),
            ][channel]
        )
        for x in range(256)
    )
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 256, 128, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + row) * 128))
        + chunk(b"IEND", b"")
    )


def run(args, tmp, page):
    root = Path(__file__).resolve().parents[1]
    page.set_content(args.html.read_text(encoding="utf-8"))
    # Bind our own file input so that display is called exactly once per file.
    page.evaluate("el('open').onchange=null")

    def load(path):
        page.locator("#open").set_input_files(path)
        return page.evaluate(CHECK)

    cases = ["fit", "radial", "directional", "dual", "ellipse"]
    for mode, expected in zip(
        cases, ["Single", "Radial", "Directional", "Specular", "Ellipse"]
    ):
        dst = tmp / (mode + ".ktx2")
        subprocess.run(
            [
                args.cli.resolve(),
                root / "examples/normal.png",
                root / "examples/roughness.png",
                "--method",
                mode,
                "-o",
                dst,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        result = load(dst)
        assert result[0] == expected and result[2] == 8
        print(mode, result, flush=True)
    files = [tmp / (name + ".png") for name in ["n", "r", "mask"]]
    for i, path in enumerate(files):
        png(path, i)
    dst = tmp / "islands.ktx2"
    report = json.loads(
        subprocess.check_output(
            [
                args.cli.resolve(),
                *files[:2],
                "--islands",
                files[2],
                "--atlas-taps",
                "8",
                "--json",
                "-o",
                dst,
            ]
        )
    )
    info = load(dst)
    assert info[0] == "Atlas" and info[2] == report["max_lod"] + 1 and info[2] > 1
    print("Two UV charts", info, flush=True)
    result = page.evaluate((root / "tests/islands.js").read_text())
    if result["actual_renderer"] != args.renderer:
        raise ValueError("Renderer changed during UV tests")
    print(result, flush=True)
    if args.evidence:
        result.update(
            device_class=args.hardware or "software",
            renderer=args.renderer,
            chromium_version=args.version,
            shader_checks=cases,
            atlas_taps=8,
            native_af=4,
        )
        with args.evidence.open("x", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
    if args.production:
        with args.csv.open("x", newline="", buffering=1) as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(
                "collection material shader layers levels verified_bytes".split()
            )
            for suite in ("ambient23", "polyhaven23"):
                folder = args.production / suite / "ten"
                for path in sorted(folder.glob("*.ktx2")):
                    w.writerow([suite, path.stem, *load(path)])
                    if page.evaluate("current.info.mode==='Specular'"):
                        print(
                            path.stem,
                            page.evaluate((root / "tests/dual_lod.js").read_text()),
                            flush=True,
                        )
                print("Checked", suite, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("html", type=Path)
    p.add_argument("cli", type=Path)
    p.add_argument("--production", type=Path)
    p.add_argument("--csv", type=Path)
    p.add_argument("--chromium", default=shutil.which("chromium"))
    p.add_argument(
        "--hardware",
        choices=("integrated", "discrete"),
        help="Run headed on a physical GPU",
    )
    p.add_argument("--evidence", type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=args.chromium,
            args=["--enable-gpu"]
            if args.hardware
            else ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
            headless=not args.hardware,
        )
        page = browser.new_page(offline=True)
        args.version = browser.version
        args.renderer = page.evaluate("""()=>{
            const g=document.createElement("canvas").getContext("webgl2");
            const ext=g?.getExtension("WEBGL_debug_renderer_info");
            return ext && g.getParameter(ext.UNMASKED_RENDERER_WEBGL);
        }""")
        if args.hardware:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
            from timing_report import SOFTWARE, renderer_identified

            if not renderer_identified(args.renderer) or SOFTWARE.search(args.renderer):
                raise ValueError("A named hardware renderer is required")
        elif not args.renderer or not re.search("swiftshader", args.renderer, re.I):
            raise ValueError("Expected the software control")
        run(args, Path(folder), page)
        browser.close()
