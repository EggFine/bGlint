"""Independent PNG input and KTX2 byte-level checks using only the Python standard library."""
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path


def png(path, w, h, pixel, depth=8):
    def chunk(name, data):
        return (struct.pack(">I", len(data)) + name + data
                + struct.pack(">I", zlib.crc32(name + data)))

    header = struct.pack(">IIBBBBB", w, h, depth, 6, 0, 0, 0)
    rows = b"".join(b"\0" + b"".join(bytes(pixel(x, y)) for x in range(w)) for y in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def run(*args, ok=True):
    result = subprocess.run([sys.argv[1], *args], capture_output=True, text=True)
    if (result.returncode == 0) != ok:
        raise RuntimeError((args, result.returncode, result.stdout, result.stderr))
    return result.stdout


def compressed(path, fmt, w, h):
    b = path.read_bytes()
    count = max(w, h).bit_length()
    assert struct.unpack_from("<9I", b, 12) == (fmt, 1, w, h, 0, 0, 1, count, 0)
    dfd, ds, kv, ks = struct.unpack_from("<4I", b, 48)
    assert dfd == 80+24*count and ds == (60 if fmt == 141 else 44) and kv == dfd+ds
    assert b[dfd+12] == (132 if fmt == 141 else 134) and b[dfd+16:dfd+18] == bytes([3, 3])
    end = len(b)
    for i in range(count):
        offset, size, raw = struct.unpack_from("<3Q", b, 80+24*i)
        assert offset % 16 == 0 and offset+size == end
        assert raw == size == 16*((w+3)//4)*((h+3)//4)
        if fmt == 145:
            assert all((x & 127) == 64 for x in b[offset:end:16])
        end = offset
        w, h = max(w//2, 1), max(h//2, 1)
    assert 0 <= end-kv-ks < 16 and not any(b[kv+ks:end])
    if shutil.which("ktx"):
        subprocess.run(["ktx", "validate", "--warnings-as-errors", path], check=True)


def read_levels(path, w, h, layers=1):
    buf = path.read_bytes()
    assert buf[:12] == b"\xabKTX 20\xbb\r\n\x1a\n"
    count = max(w, h).bit_length()
    assert struct.unpack_from("<9I", buf, 12) == (37, 1, w, h, 0, layers if layers > 1 else 0, 1, count, 0)
    dfd, dsize, kvd, ksize = struct.unpack_from("<4I", buf, 48)
    assert dfd == 80 + 24 * count and dsize == 92 and kvd == dfd + dsize
    assert b"KTXwriter\0bGlint " in buf[kvd:kvd+ksize]
    assert (b"dual-xy-r-weight-v1" in buf[kvd:kvd+ksize]) == (layers == 2)
    end = len(buf)
    levels = []
    for i in range(count):
        offset, size, raw = struct.unpack_from("<3Q", buf, 80+24*i)
        assert raw == size == 4*w*h*layers and offset+size == end and offset % 4 == 0
        levels.append(buf[offset:end])
        end = offset
        w, h = max(1, w//2), max(1, h//2)
    assert end == kvd+ksize
    if shutil.which("ktx"):
        subprocess.run(["ktx", "validate", "--warnings-as-errors", path], check=True)
    return levels


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    n, r, out = (root / name for name in ["normal.png", "rough.png", "out.ktx2"])
    version = run("--version").strip()
    help_text = run("--help")
    assert version and help_text.startswith(f"bGlint v{version} ")
    assert "Usage: bglint " in help_text and "RGBA8" in help_text
    png(n, 5, 3, lambda x, y: (128, 128, 255, 255))
    png(r, 5, 3, lambda x, y: (12, 255 if x == 4 and y == 2 else 0, 0, 255))
    run(n, r, "--channel", "g", "--method", "box", "-o", out)
    levels = read_levels(out, 5, 3)
    assert levels[0][:4] == bytes([128, 128, 255, 0])
    assert levels[1][3::4] == bytes([0, 34])
    assert levels[2][3] == 17
    before = out.read_bytes()
    run(n, r, "-o", out, ok=False)
    assert out.read_bytes() == before
    run(n, r, "-o", n, ok=False)

    mask = root/"charts.png"
    png(mask, 16, 8, lambda x,y: (1 if x<4 else 2 if x>=12 else 0,0,0,255))
    png(n, 16, 8, lambda x,y: (128,128,0 if 4<=x<12 else 255,255))
    png(r, 16, 8, lambda x,y: (30 if x<4 else 210,0,0,255))
    out = root/"atlas.ktx2"
    info = json.loads(run(n,r,"--islands",mask,"--json","-o",out))
    assert info["stop"]=="overlapping_padding" and info["levels"]==3 and info["max_lod"]==2
    assert b"clamp-xyz-r-v1" in out.read_bytes()[:512]
    if shutil.which("ktx"):
        subprocess.run(["ktx","validate","--warnings-as-errors",out], check=True)
    tapped = json.loads(run(n,r,"--islands",mask,"--atlas-taps","8","--json","-o",root/"line.ktx2"))
    assert tapped["atlas_taps"] == 8 and tapped["padding"] == 4 and tapped["max_lod"] == 0
    for bad in (["--atlas-taps","4","--padding","1"],["--atlas-taps","17"],
                ["--address","repeat"],["--padding","5"],["--method","auto"]):
        run(n,r,"--islands",mask,*bad,"-o",root/"badmask.ktx2",ok=False)
        assert not (root/"badmask.ktx2").exists()
    png(mask,8,16,lambda x,y:(1,0,0,255))
    run(n,r,"--islands",mask,"-o",root/"badmask.ktx2",ok=False)
    png(n, 16, 8, lambda x, y: (174 if x % 2 else 81, 148, 245, 255))
    png(r, 16, 8, lambda x, y: (50, 80, 120, 255))
    for method in ("vmf", "fit"):
        path = root / (method + ".ktx2")
        run(n, r, "--method", method, "--output", path, "--flip-y", "--threads", "2")
        levels = read_levels(path, 16, 8)
        assert levels[0][1] < 128 and levels[0][3] == 50
        assert levels[-1][3] > 50

    dual = root / "dual.ktx2"
    result = json.loads(run(n, r, "--method", "dual", "--json", "-o", dual))
    assert result["layers"] == 2 and result["levels"] == 5
    assert result["bytes"] == dual.stat().st_size and result["method"] == "dual"
    assert len(result["mips"]) == 4
    for mip in result["mips"]:
        assert mip["stored_probe_rmse"] <= mip["single_probe_rmse"]
    layers = read_levels(dual, 16, 8, 2)
    for data in layers:
        half = len(data)//2
        for i in range(0, half, 4):
            assert data[i+3]+data[i+half+3] == 255
    assert layers[0][2] == 50 and layers[0][:3] == layers[0][256:259]
    assert layers[-1][0] != layers[-1][4] and result["mips"][-1]["split"] == 1
    refined = root / "refine.ktx2"
    run(n, r, "--method", "refine", "-o", refined)
    fit = root / "single.ktx2"
    run(n, r, "--method", "fit", "-o", fit)
    for a, b in zip(read_levels(fit, 16, 8), read_levels(refined, 16, 8)):
        for c in range(3):
            assert a[c::4] == b[c::4]
    joint = root / "joint.ktx2"
    run(n, r, "--method", "joint", "-o", joint)
    assert read_levels(joint, 16, 8)[0] == read_levels(fit, 16, 8)[0]
    assert joint.stat().st_size == fit.stat().st_size
    run(n, r, "--no-joint", "--method", "joint", "-o", root / "conflict.ktx2", ok=False)
    box6, vmf6 = root / "box6.ktx2", root / "vmf6.ktx2"
    for method, path in [("box", box6), ("vmf", vmf6)]:
        run(n, r, "--method", method, "-o", path)
    for limit in (1, 2):
        dest = root / f"auto{limit}.ktx2"
        stats = json.loads(run(n, r, "--method", "auto", "--json", "--max-layers",
                               str(limit), "--threads", "2", "-o", dest))
        decision = stats["assessment"]
        assert stats["max_layers"] == limit and ("min_error_drop" in stats) == (limit == 2)
        assert decision["directions"] == 24 and ("dual" in decision) == (limit == 2)
        assert stats["layers"] <= limit and decision["single"] in ("box", "vmf", "fit", "refine", "joint")
        assert "joint" in decision and decision["baseline"] == "vmf"
        assert not decision[decision["selected"]]["regressions"]
        assert decision["vmf"]["worst_increase"] == 0
        chosen = {"fit": fit, "refine": refined, "dual": dual, "joint": joint, "box": box6, "vmf": vmf6}[decision["selected"]]
        assert dest.read_bytes() == chosen.read_bytes()
        read_levels(dest, 16, 8, stats["layers"])
        legacy = root / f"legacy{limit}.ktx2"
        old = json.loads(run(n, r, "--method", "auto", "--no-joint", "--json", "--max-layers",
                             str(limit), "-o", legacy))["assessment"]
        assert "joint" not in old and old["single"] in ("fit", "refine")
        assert legacy.read_bytes() == {"fit": fit, "refine": refined, "dual": dual}[old["selected"]].read_bytes()
    directional = root / "directional.ktx2"
    extra = json.loads(run(n, r, "--method", "directional", "-o", directional, "--json"))
    assert extra["method"] == "directional" and extra["peak_source"] == decision["single"]
    assert extra["layout"] == "directional-xy-tail-peak-v1" and extra["layers"] == 1
    assert extra["layout"].encode() in directional.read_bytes()[:512]
    assert extra["bytes"] == directional.stat().st_size
    radial = root / "radial.ktx2"
    info = json.loads(run(n, r, "--method", "radial", "-o", radial, "--json"))
    assert info["layout"] == "radial-xyz-peak-v1" and info["layout"].encode() in radial.read_bytes()[:512]
    assert info["audit"]["directions"] == 16 and info["audit"]["risky"] <= 16
    levels = read_levels(radial, 16, 8)
    assert levels[0] == read_levels(root / "auto1.ktx2", 16, 8)[0]
    assert info["peak_source"] == decision["single"] and info["bytes"] == radial.stat().st_size
    variant = read_levels(directional, 16, 8)
    assert variant[0][2::4] == variant[0][3::4]
    for a, b, c in zip(variant, read_levels(vmf6, 16, 8), read_levels(root / "auto1.ktx2", 16, 8)):
        assert a[0::4] == b[0::4] and a[1::4] == b[1::4] and a[3::4] == c[3::4]
    for method in ("directional", "radial"):
        for fmt in ("bc7", "bc5-bc7"):
            out = root / (method + fmt + ".ktx2")
            second = root / (method + "-zw.ktx2")
            extra = ["--roughness-output", second] if fmt == "bc5-bc7" else []
            info = json.loads(run(n, r, "--method", method, "--format", fmt, "-o", out, *extra, "--json"))
            compressed(out, 141 if extra else 145, 16, 8)
            if extra:
                compressed(second, 145, 16, 8)
                assert (method+"-zw-bc7-v1").encode() in second.read_bytes()[:512]
            assert info["angular_method"] == method and info["final_loss"] <= info["initial_loss"]
    for options in (["--legacy"], ["--max-layers", "1"], ["--feedback"]):
        run(n, r, "--method", "directional", *options, "-o", root / "invalid.ktx2", ok=False)
        assert not (root / "invalid.ktx2").exists()
    merged = root / "merged.ktx2"
    prior = json.loads(run(n, r, "--method", "auto", "--legacy", "--json",
                           "-o", root / "prior.ktx2"))["assessment"]
    assert prior["directions"] == 12 and "joint" in prior and "vmf" not in prior
    run(n, r, "--legacy", "-o", root / "bad-legacy.ktx2", ok=False)
    info = json.loads(run(n, r, "--method", "dual", "--min-improvement", "1",
                          "--json", "-o", merged))
    assert all(m["split"] == 0 for m in info["mips"])
    for data in read_levels(merged, 16, 8, 2):
        half = len(data)//2
        assert all(data[i:i+3] == data[i+half:i+half+3] for i in range(0, half, 4))

    info = json.loads(run(n, r, "--method", "dual", "--min-error-drop", "5",
                          "--json", "-o", root / "drop.ktx2"))
    assert all(m["split"] == 0 for m in info["mips"])
    bad = root / "bad.ktx2"
    for opt in (("--threads", "-1"), ("--threads", "2x"), ("--method", "foo"),
                ("--method", "auto", "--max-layers", "0"),
                ("--method", "auto", "--max-layers", "3"), ("--max-layers", "1"),
                ("--method", "auto", "--max-layers", "1", "--min-error-drop", "0.1"),
                ("--method", "refine", "--min-improvement", "0.01"),
                ("--channel", "z"), ("--unknown", "1"), ("--min-improvement", "0"),
                ("--method", "dual", "--min-improvement", "nan"),
                ("--method", "dual", "--min-improvement", "-1"),
                ("--method", "dual", "--min-error-drop", "nan"),
                ("--method", "dual", "--min-error-drop", "-0.25")):
        run(n, r, "-o", bad, *opt, ok=False)
    png(r, 1, 1, lambda x, y: (5, 5, 5, 255))
    run(n, r, "-o", bad, ok=False)
    png(n, 1, 1, lambda x, y: (128, 128, 255, 255))
    tiny = root / "tiny.ktx2"
    assert json.loads(run(n, r, "-o", tiny, "--method", "dual", "--json"))["mips"] == []
    assert len(read_levels(tiny, 1, 1, 2)[0]) == 8
    png(n, 1, 1, lambda x, y: (127, 127, 1, 255))
    run(n, r, "-o", bad, ok=False)
    # Values share high bytes. A truncated 8-bit decoder would return 0 and 0.
    hi = root / "high.ktx2"
    png(n, 2, 1, lambda x, y: (128, 128, 255, 255))
    png(r, 2, 1, lambda x, y: struct.pack(">4H", 0, 255*x, 0, 65535), 16)
    run(n, r, "-o", hi, "--channel", "g", "--method", "box")
    levels = read_levels(hi, 2, 1)
    assert levels[0][3::4] == bytes([0, 1]) and levels[1][3] == 0
    png(n, 2, 1, lambda x, y: struct.pack(">4H", 32768, 32768, 65535, 65535), 16)
    run(n, r, "-o", root / "both.ktx2")
    assert read_levels(root / "both.ktx2", 2, 1)[0][:4] == bytes([128, 128, 255, 0])
    png(n, 2, 1, lambda x, y: struct.pack(">4H", 32768, 32768, 32766, 65535), 16)
    run(n, r, "-o", bad, ok=False)
    png(n, 7, 5, lambda x, y: (64+20*x, 98+14*y, 238, 255))
    png(r, 7, 5, lambda x, y: (40+x*25, 85, 118, 255))
    for fmt in ("bc5-bc7", "bc7"):
        pair = fmt == "bc5-bc7"
        target, second = root / (fmt+".ktx2"), root / "rough-plane.ktx2"
        extra = ["--roughness-output", second] if pair else []
        info = json.loads(run(n, r, "--method", "auto", "--format", fmt, "--json", "-o", target, *extra))
        assert info["format"] == fmt and info["assessment"]["selected"] == info["selected"]
        assert info["levels"] == 3 and info["bytes"] == target.stat().st_size + (second.stat().st_size if pair else 0)
        assert info["assessment"]["baseline"] == "vmf" and not info["assessment"][info["selected"]]["regressions"]
        compressed(target, 141 if pair else 145, 7, 5)
        if pair:
            compressed(second, 145, 7, 5)
    for opts in (["--format","bc5-bc7"], ["--format","bc5-bc7","--roughness-output",bad],
                 ["--format","bc5-bc7","--roughness-output",second],
                 ["--format","bc5-bc7","--roughness-output",root/"missing"/"r.ktx2"],
                 ["--format","bc7","--method","dual"], ["--format","bc7","--method","auto","--legacy"],
                 ["--format","bc7","--method","auto","--max-layers","2"], ["--feedback"],
                 ["--format","bc5"], ["--format","bc7","--roughness-output",bad]):
        run(n, r, "-o", bad, *opts, ok=False)
        assert not bad.exists()
    feedback = json.loads(run(n, r, "--format", "bc7", "--method", "auto", "--feedback",
                              "--json", "-o", root / "trial.ktx2"))
    assert not feedback["feedback"]["accepted"] or feedback["feedback"]["attempted"]
    n.write_bytes(b"not a png")
    run(n, r, "-o", bad, ok=False)
    assert not bad.exists()

# Explicitly inspect the selection and prove that the chosen bytes match its shader.
with tempfile.TemporaryDirectory() as tmp:
    dst = Path(tmp)
    ex = Path(__file__).resolve().parents[1]/"examples"
    files = [ex/"normal.png", ex/"roughness.png"]
    choice = json.loads(run(*files, "--method", "guarded", "--json","-o",dst/"choice.ktx2"))
    inspection = choice["inspection"]
    votes = [p["accepted"] for p in inspection["passes"]]
    assert len(votes) == 2 and inspection["agreement"] == (votes[0] == votes[1])
    assert inspection["use_radial"] == (all(votes) and all(inspection["checks"].values()))
    assert 0 <= inspection["worst_probe"] < 96
    assert inspection["checks"]["risks"] == (inspection["risky"] <= 6)
    assert inspection["checks"]["legacy"] == (inspection["legacy_risky"] <= 2)
    experimental = json.loads(run(*files, "--method", "guarded", "--json","--guard-study","-o",dst/"study.ktx2"))
    assert experimental["inspection"] == inspection and experimental["study"]["count"] in (0,48)
    assert (dst/"study.ktx2").read_bytes() == (dst/"choice.ktx2").read_bytes()
    run(*files,"--guard-study","--json","-o",dst/"bad.ktx2",ok=False)
    assert len(inspection["probes"]) == 96 and choice["schema"] == 5
    assert all(0 <= x < 1 for p in inspection["probes"] for x in p["uv"])
    args = ["--method","radial"] if inspection["use_radial"] else ["--method","auto","--max-layers","1"]
    run(*files,*args,"-o",dst/"ref.ktx2")
    assert (dst/"ref.ktx2").read_bytes() == (dst/"choice.ktx2").read_bytes()
    run(*files,"--method","guarded","--format","bc7","-o",dst/"bad.ktx2",ok=False)
    pair = ["--method","guarded","--json","--comparison-output",dst/"other.ktx2"]
    paired = json.loads(run(*files,*pair,"-o",dst/"main.ktx2"))
    assert paired["inspection"] == inspection
    assert {paired["layout"],paired["comparison_layout"]} == {"single-xyz-r-v1","radial-xyz-peak-v1"}
    assert (dst/"main.ktx2").read_bytes() == (dst/"choice.ktx2").read_bytes()
    other = ["--method","auto","--max-layers","1"] if inspection["use_radial"] else ["--method","radial"]
    run(*files,*other,"-o",dst/"alternative.ktx2")
    assert (dst/"alternative.ktx2").read_bytes() == (dst/"other.ktx2").read_bytes()
    run(*files,*pair,"-o",dst/"oops.ktx2",ok=False)
    run(*files,"--comparison-output",dst/"ignored.ktx2","-o",dst/"oops.ktx2",ok=False)
    run(*files,*pair[:-1],dst/"absent"/"other.ktx2","-o",dst/"oops.ktx2",ok=False)
    assert not (dst/"oops.ktx2").exists()
    ellipse = dst/"ellipse.ktx2"
    result = json.loads(run(*files, "--method","ellipse", "--json", "-o",ellipse))
    assert result["shaped"] > 0 and result["layers"] == 2
    assert b"ellipse-xyz-r-q-v1" in ellipse.read_bytes()[:512]
    assert b"dual-xy-r-weight-v1" not in ellipse.read_bytes()[:512]
    if shutil.which("ktx"):
        subprocess.run(["ktx","validate","--warnings-as-errors",ellipse],check=True)
    run(*files,"--method","ellipse","--format","bc7","-o",dst/"bad.ktx2",ok=False)
    for layout in ("bc7", "bc5-bc7"):
        params = ["--method","auto","--format",layout,"--perceptual","--json"]
        output = dst/(layout+".ktx2")
        if layout=="bc5-bc7":
            params+=["--roughness-output",dst/"second.ktx2"]
        d = json.loads(run(*files,*params,"-o",output))
        proposal, initial, score = d["perceptual"],d["feedback"],d["assessment"][d["selected"]]
        assert 0 <= proposal["applied_blocks"] <= proposal["proposed_blocks"]
        assert proposal["accepted"] == bool(proposal["applied_blocks"])
        assert proposal["local_before"] >= proposal["local_proposal"]
        assert score["highlight"] <= initial["initial_highlight"] and score["motion"] <= initial["initial_motion"]
        run(*files,*params,"--feedback","-o",dst/"rejected.ktx2",ok=False)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from bglint_blender import read_mip
    assert read_mip(ellipse, 1)[:3] == ("ellipse", 64, 64)
    for mode in ("dual", "fit", "directional", "radial"):
        path = dst / ("preview-" + mode + ".ktx2")
        run(*files, "--method", mode, "-o", path)
        if mode in ("dual", "fit"):
            assert read_mip(path, 7)[:3] == ("dual" if mode == "dual" else "single", 1, 1)
        else:
            try:
                read_mip(path, 1)
            except ValueError:
                continue
            raise AssertionError("Angular data was mistaken for a normal map")
    assert read_mip(path,1,peak_preview=True)[:3]==("radial",64,64)
    truncated = dst / "truncated.ktx2"
    truncated.write_bytes(ellipse.read_bytes()[:-8])
    for path, lod in [(truncated, 0), (ellipse, 8), (output, 1)]:
        try:
            read_mip(path, lod)
        except ValueError:
            continue
        raise AssertionError("Invalid preview input accepted")
