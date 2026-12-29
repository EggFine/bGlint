"""Frozen motion evaluation. Yaw and pitch are radians, light azimuth is degrees."""

from pathlib import Path
import json
from paths26 import path


def tracks():
    return [
        path("camera-slab", "plane", 4, 4, 0.65, 0.39, -0.37, 0.09, 19, 19),
        path("camera-hoop", "ring", 1, 2, -0.51, 0.14, 0.63, 0.16, 82, 82),
        path("camera-orb", "sphere", 4, 2, 0.29, 0.54, 0.42, -0.19, -113, -113),
        path("camera-vessel", "bottle", 1, 4, 3.42, 0.20, -0.43, -0.12, 66, 66),
        path("light-slab", "plane", 4, 2, 0.57, 0.33, 0, 0, -139, 43),
        path("light-hoop", "ring", 4, 4, 0.43, 0.52, 0, 0, -75, 72),
        path("light-orb", "sphere", 1, 1, -0.40, 0.35, 0, 0, 115, -50),
        path("light-vessel", "bottle", 1, 2, 3.25, 0.08, 0, 0, -158, 61),
        path("joint-slab", "plane", 1, 2, 0.79, 0.22, -0.29, 0.17, -122, 21),
        path("joint-hoop", "ring", 4, 1, 0.14, 0.44, 0.56, -0.23, 67, -123),
        path("joint-orb", "sphere", 4, 4, -0.13, 0.24, -0.69, 0.09, -46, 151),
        path("joint-vessel", "bottle", 1, 2, 3.12, 0.29, 0.51, -0.11, 146, -74),
    ]


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "docs/v211/paths.json"
    out.write_text(
        json.dumps(dict(schema="bglint-motion-1", tracks=tracks()), indent=2) + "\n"
    )
