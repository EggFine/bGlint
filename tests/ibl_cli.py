"""Bounded RGBE decode, invalid scanlines and finite reference outputs."""
from pathlib import Path
import json
import math
import subprocess
import sys
import tempfile

examples = Path(__file__).resolve().parents[1] / "examples"
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)/"test.hdr"
    cmd = [sys.argv[1], examples/"normal.png", examples/"roughness.png", path, "128"]
    prefix = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 4 +X 8\n"
    line = bytes([2,2,0,8,136,128,136,128,136,128,136,129])
    path.write_bytes(prefix + line*4)
    r = json.loads(subprocess.check_output(cmd))
    for k in ("auto_log_rgb","radial_log_rgb"):
        assert math.isfinite(r[k]) and r[k] >= 0
    output=Path(folder)/"hdr.ktx2"
    selection=json.loads(subprocess.check_output([*cmd,"--select",output]))
    held=selection["validation"]
    assert held[selection["selected"]]["log_rgb"]<=held["single"]["log_rgb"]
    assert selection["levels_tested"]==4 and output.is_file()
    saved=output.read_bytes()
    assert subprocess.run([*cmd,"--select",output],capture_output=True).returncode==1
    assert output.read_bytes()==saved
    for data in (prefix+line*3, prefix+line[:4]+bytes([137,0]), prefix+line[:4]+bytes([0]),
                 b"not an HDR file", prefix.replace(b"+X 8", b"+X 500000")):
        path.write_bytes(data)
        result = subprocess.run(cmd, capture_output=True)
        assert result.returncode == 1 and not result.stdout
