"""Compare bGlint's reference block decoder with Pillow's BCn implementation."""
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "fixture"
    subprocess.run([sys.argv[1], path], check=True)
    raw = path.read_bytes()
    assert len(raw) == 256*160
    for offset in range(0, len(raw), 160):
        data = raw[offset:offset+160]
        xy = Image.frombytes("RGB", (4, 4), data[:16], "bcn", (5, "BC5")).tobytes()
        rgba = Image.frombytes("RGBA", (4, 4), data[16:32], "bcn", (7, "BC7")).tobytes()
        assert rgba == data[96:]
        for i in range(16):
            assert xy[3*i:3*i+2] == data[32+4*i:34+4*i]
            assert rgba[4*i+1] == data[35+4*i]
print("256 BC5 and 256 BC7 blocks matched Pillow byte for byte")
