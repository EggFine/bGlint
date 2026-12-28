"""Exercise determinism, format tags and paired outputs across worker counts."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

exe = Path(sys.argv[1]).resolve()
examples = Path(__file__).resolve().parents[1] / "examples"
cases = [
    ["--method", "guarded"],
    ["--method", "ellipse"],
    ["--method", "auto", "--format", "bc7", "--perceptual"],
    ["--method", "auto", "--format", "bc5-bc7", "--perceptual"],
]
with tempfile.TemporaryDirectory() as temp:
    for i, case in enumerate(cases):
        for workers in (1, 4):
            paths = [Path(temp) / f"{i}-{workers}.ktx2"]
            args = [
                exe,
                examples / "normal.png",
                examples / "roughness.png",
                "--json",
                "--threads",
                str(workers),
                *case,
                "-o",
                paths[0],
            ]
            if "bc5-bc7" in case:
                paths.append(Path(temp) / f"{i}-{workers}-r.ktx2")
                args.extend(["--roughness-output", paths[1]])
            data = json.loads(subprocess.check_output(args))
            data.pop("bake_ms", None)
            result = (data, [p.read_bytes() for p in paths])
            if workers == 1:
                previous = result
            else:
                assert result == previous, case
print("Stable reports and output bytes for", len(cases), "configurations")
