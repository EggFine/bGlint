"""Exercise whole-material HDR selection with held-out cameras and bias measurements."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("tool", type=Path)
p.add_argument("panoramas", type=Path)
p.add_argument("out", type=Path)
p.add_argument(
    "--expanded", action="store_true", help="Four additional Poly Haven CC0 skies"
)
args = p.parse_args()
root = Path(__file__).resolve().parents[1] / "examples"
with (
    tempfile.TemporaryDirectory() as tmp,
    args.out.open("x", newline="", buffering=1) as f,
):
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        "environment material samples proposed selected camera layout log_rgb relative_bias".split()
    )
    for sky, digest in [
        (
            "venice_sunset",
            "92fe2b29b1957828fb8925a57633540bbba5bf380d9285ed553443e834249352",
        ),
        (
            "studio_small_08",
            "f6a989f89432eb4eee3191364a9c1ceed195c4ec3544173a3c04fd96cb91d0ba",
        ),
    ] + (
        [
            (
                "brown_photostudio_02",
                "469abc5e6035b6c450bae8adbb448f8d1fa7c51d9e384e501516c28352c91b58",
            ),
            (
                "kiara_1_dawn",
                "ee70fb8c8fb3e34566802191d83b299e179ecc392b97639e6c750f66e161c8e2",
            ),
            (
                "kloppenheim_06",
                "e3f27189b1e8fdeeaa7aa1f4dc4aad54a4c4294870dc89ad23479d563e3a0f70",
            ),
            (
                "spruit_sunrise",
                "38199a31e945906f6778431e989256a92d9d78b0cfc0f902accad9f5244bf50f",
            ),
        ]
        if args.expanded
        else []
    ):
        hdr = args.panoramas / (sky + ".hdr")
        assert hashlib.sha256(hdr.read_bytes()).hexdigest() == digest
        for name, n, r in [
            ("waves", "normal", "roughness"),
            ("rocks", "rocks_ground_01_nor_gl", "rocks_ground_01_Rough"),
        ]:
            for samples in [512, 4096]:
                out = Path(tmp) / f"{name}-{sky}-{samples}.ktx2"
                info = json.loads(
                    subprocess.check_output(
                        [
                            args.tool.resolve(),
                            root / (n + ".png"),
                            root / (r + ".png"),
                            hdr,
                            str(samples),
                            "--select",
                            out,
                        ]
                    )
                )
                subprocess.run(
                    ["ktx", "validate", "--warnings-as-errors", out], check=True
                )
                held = info["validation"]
                assert held[info["selected"]]["log_rgb"] <= held["single"]["log_rgb"]
                for camera in ["training", "validation"]:
                    for layout, s in info[camera].items():
                        writer.writerow(
                            [
                                sky,
                                name,
                                samples,
                                info["proposed"],
                                info["selected"],
                                camera,
                                layout,
                                s["log_rgb"],
                                s["relative_bias"],
                            ]
                        )
