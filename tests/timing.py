"""Synthetic times exercise aggregation only. Never publish these as measurements."""

import json
from pathlib import Path
import sys
import tempfile
from math import pi, sin

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "bench"))
from timing_report import merge, GPU

d = json.loads((root / "docs/v09/software-timing.json").read_bytes())
with tempfile.TemporaryDirectory() as stage:
    files = []

    def add():
        path = Path(stage) / f"{len(files)}.json"
        path.write_text(json.dumps(d))
        files.append(path)

    add()
    d.update(
        renderer="fixture",
        mesh="plane",
        anisotropy=4,
        repeat=2,
        light_degrees=32,
        texture_size=[1024, 1024],
        software_renderer_detected=False,
        clock=GPU,
        device_class="integrated",
        driver_reported_by_operator="test",
        os="test",
        power="test",
        chromium_version="fixture",
        compression=None,
        left="joint",
        guard_radial=True,
        input_sha256=["a" * 64, "b" * 64],
        sync_ms=None,
        version="2.1",
    )
    d["camera_yaw_pitch_radians"] = [
        [0.54 + 0.32 * i / 23, 0.36 + 0.045 * sin(pi * i / 23)] for i in range(24)
    ]
    for role, ms in (("single", 10), ("radial", 12), ("guarded", 12)):
        d.update(
            route=role,
            right="joint" if role == "single" else "radial",
            pairs=[dict(ms=[10, ms], left_first=i % 2 == 0) for i in range(24)],
            gpu_ms=[dict(median_ms=t, p95_ms=t) for t in (10, ms)],
        )
        for i in range(3):
            d["launch"] = role + str(i)
            add()
    add()
    d["launch"] = "bad"
    d["pairs"][0]["ms"][0] = 0
    add()
    report = merge(files)
    assert len(report["rejected"]) == 3, report
    assert report["groups"][0]["status"] == "over budget"
    assert merge(files[:9])["groups"][0]["status"] == "missing runs"
    print(
        "Verified paired timing groups, duplicate rejection, software and invalid clocks"
    )

    # The moving-light path must stay separate, with a fixed camera.
    sweep=[]
    for item in files[1:10]:
        r=json.loads(item.read_bytes())
        r.update(motion_path="light",light_path_degrees=[-148+180*i/23 for i in range(24)],
                 camera_yaw_pitch_radians=[[.54,.36]]*24,launch="light-"+r["launch"])
        dest=item.with_name("light-"+item.name)
        dest.write_text(json.dumps(r))
        sweep.append(dest)
    combined=merge(files[1:10]+sweep)
    assert len(combined["groups"])==2 and not combined["rejected"]
    r["light_path_degrees"][-1]=31
    dest.write_text(json.dumps(r))
    assert merge(sweep)["rejected"]
    assert merge(sweep)["groups"][0]["status"]=="missing runs"
