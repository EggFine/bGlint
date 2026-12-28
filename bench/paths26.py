"""Generate the locked 24-material motion protocol. Angles are radians, radians, degrees."""

import json
import math
from pathlib import Path


def path(name, mesh, af, repeat, yaw, pitch, travel, rise, start, end):
    frames = []
    for i in range(12):
        t = i / 11
        frames.append(
            [
                yaw + t * travel,
                pitch + math.sin(math.pi * t) * rise,
                start + t * (end - start),
            ]
        )
    return dict(name=name, mesh=mesh, af=af, repeat=repeat, samples=64, frames=frames)


def tracks():
    return [
        path("camera-flat", "plane", 1, 2, 0.54, 0.36, 0.32, 0.045, 32, 32),
        path("camera-ring", "ring", 4, 2, 0.21, 0.30, -0.47, 0.11, -125, -125),
        path("camera-round", "sphere", 1, 4, -0.23, 0.41, 0.61, -0.16, 85, 85),
        path("camera-bottle", "bottle", 4, 2, 3.14, 0.26, 0.39, 0.08, -76, -76),
        path("light-flat", "plane", 4, 2, 0.54, 0.36, 0, 0, -148, 32),
        path("light-ring", "ring", 1, 1, 0.32, 0.22, 0, 0, -115, 55),
        path("light-round", "sphere", 4, 2, 0.68, 0.45, 0, 0, 130, -10),
        path("light-bottle", "bottle", 1, 4, 3.05, 0.19, 0, 0, -80, 70),
        path("joint-flat", "plane", 1, 8, 0.42, 0.28, 0.41, 0.12, -83, 57),
        path("joint-ring", "ring", 4, 2, 0.5, 0.33, -0.51, -0.07, 105, -66),
        path("joint-round", "sphere", 1, 2, -0.2, 0.18, 0.35, 0.15, 52, -110),
        path("joint-bottle", "bottle", 4, 1, 3.25, 0.23, 0.61, 0.16, -137, 50),
    ]


def screen():
    return [
        path("check-camera", "bottle", 1, 2, 3.08, 0.25, 0.32, 0.045, 32, 32),
        path("check-light", "plane", 4, 2, 0.49, 0.31, 0, 0, -130, 50),
        path("check-joint", "ring", 1, 2, 0.29, 0.32, 0.39, 0.06, -98, 72),
    ]


if __name__ == "__main__":
    for name, paths in [("motion", screen()), ("evaluation", tracks())]:
        dest = Path(__file__).resolve().parents[1] / (
            "examples/motion.json" if name == "motion" else "docs/v26/paths.json"
        )
        dest.write_text(
            json.dumps({"schema": "bglint-motion-1", "tracks": paths}, indent=2) + "\n"
        )
