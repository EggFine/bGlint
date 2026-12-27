"""Independent PNG input and KTX2 byte-level checks using only the Python standard library."""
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


def read_levels(path, w, h):
    buf = path.read_bytes()
    assert buf[:12] == b"\xabKTX 20\xbb\r\n\x1a\n"
    count = max(w, h).bit_length()
    assert struct.unpack_from("<9I", buf, 12) == (37, 1, w, h, 0, 0, 1, count, 0)
    dfd, dsize, kvd, ksize = struct.unpack_from("<4I", buf, 48)
    assert dfd == 80 + 24 * count and dsize == 92 and kvd == dfd + dsize
    assert b"KTXwriter\0GlintBake " in buf[kvd:kvd+ksize]
    end = len(buf)
    levels = []
    for i in range(count):
        offset, size, raw = struct.unpack_from("<3Q", buf, 80+24*i)
        assert raw == size == 4*w*h and offset+size == end and offset % 4 == 0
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
    assert "RGBA8" in run("--help")
    assert run("--version").strip()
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

    png(n, 16, 8, lambda x, y: (174 if x % 2 else 81, 148, 245, 255))
    png(r, 16, 8, lambda x, y: (50, 80, 120, 255))
    for method in ("vmf", "fit"):
        path = root / (method + ".ktx2")
        run(n, r, "--method", method, "--output", path, "--flip-y", "--threads", "2")
        levels = read_levels(path, 16, 8)
        assert levels[0][1] < 128 and levels[0][3] == 50
        assert levels[-1][3] > 50

    bad = root / "bad.ktx2"
    for opt in (("--threads", "-1"), ("--threads", "2x"), ("--method", "foo"),
                ("--channel", "z"), ("--unknown", "1")):
        run(n, r, "-o", bad, *opt, ok=False)
    png(r, 1, 1, lambda x, y: (5, 5, 5, 255))
    run(n, r, "-o", bad, ok=False)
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
    n.write_bytes(b"not a png")
    run(n, r, "-o", bad, ok=False)
    assert not bad.exists()
