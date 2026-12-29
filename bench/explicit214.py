"""Double precision footprint integration and independent GLSL evaluation of raw KTX2 taps."""

import argparse
import base64
import csv
import json
import struct
from pathlib import Path

import numpy as np
from sweep_protocol import DOCS, files, manifest, path_for, sha

KINDS = ("light", "uv")
LODS = (1.5, 3.25)
SITES = 16
FRAMES = 12
TOL = 1e-4
SHADER = DOCS.parent / "shaders/bglint.glsl"
PROGRAM = Path(__file__).with_name("probe214.js")


def level(data, n):
    offset, size, _ = struct.unpack_from("<QQQ", data, 80 + 24 * n)
    assert size == 4 * (1024 >> n) ** 2
    return np.frombuffer(data, np.uint8, size, offset).reshape(1024 >> n, 1024 >> n, 4)


def normalize(a):
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


def dot(a, b):
    return np.sum(a * b, axis=-1)


def transition(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def radiance(data, view, light, radial=False):
    v = data[..., :3] / 127.5 - 1
    n = normalize(v)
    h = normalize(view + light)
    nv, nl, nh = dot(n, view), dot(n, light), np.minimum(1, dot(n, h))
    r = data[..., 3] / 255.0
    if radial:
        loss = np.clip(1 - np.linalg.norm(v, axis=-1), 0, 0.22)
        r -= (
            np.minimum(r, 0.85 * loss)
            * (1 - transition(nh, 0.7071067812, 0.8660254038))
            * transition(dot(view, light), 0.5, 0.8660254038)
        )
    alpha2 = np.maximum(0.075, r) ** 4
    d = 1 - nh**2 * (1 - alpha2)
    g = nl * np.sqrt(nv**2 * (1 - alpha2) + alpha2) + nv * np.sqrt(
        nl**2 * (1 - alpha2) + alpha2
    )
    return np.divide(
        0.5 * nl * alpha2,
        np.pi * d**2 * g,
        out=np.zeros_like(g),
        where=(nv > 0) & (nl > 0) & (nh > 0),
    )


def box_indices(corner, n):
    k = np.arange(n)
    return corner[:, 1, None, None] + k[None, :, None], corner[:, 0, None, None] + k[
        None, None, :
    ]


def probes(base, other, angles, lod, kind):
    count = SITES * FRAMES
    pixels = np.empty((count, 137, 4), dtype=np.uint8)
    params = np.zeros((count, 4, 4))
    width = 2**lod
    s, t = np.indices((SITES, FRAMES)).reshape(2, -1)
    xy = np.column_stack((s, (7 * s) % SITES)) * 1024.0 / SITES
    if kind == "uv":
        xy += t[:, None] * width * [0.37, 0.29]
    phi = np.radians(np.asarray(angles)[t if kind == "light" else np.full(count, 7)])
    v, l = np.radians([55, 50])
    view = params[:, 2, :3]
    light = params[:, 3, :3]
    view[:] = [np.sin(v), 0, np.cos(v)]
    light[:] = np.column_stack(
        (np.sin(l) * np.cos(phi), np.sin(l) * np.sin(phi), np.full(count, np.cos(l)))
    )
    start = np.floor(xy - width / 2).astype(int)
    y, x = box_indices(start, 11)
    cells = level(base, 0)[y % 1024, x % 1024]
    pixels[:, :121] = cells.reshape(count, 121, 4)
    params[:, 0, :2] = xy - width / 2 - start
    params[:, 0, 2:] = [width, lod % 1]

    # CPU integration uses unwrapped absolute cell coordinates.
    def weight(centers, position):
        return np.clip(
            width / 2 + 0.5 - np.abs(centers + 0.5 - position[:, None, None]), 0, 1
        )

    weights = weight(x, xy[:, 0]) * weight(y, xy[:, 1])
    assert np.allclose(weights.sum((1, 2)), width * width, rtol=0, atol=1e-10)
    ref = (
        np.sum(
            weights * radiance(cells, view[:, None, None], light[:, None, None]),
            axis=(1, 2),
        )
        / width**2
    )
    filtered = np.zeros((2, count, 4))
    for j, n in enumerate([int(lod), int(lod) + 1]):
        uv = xy / (2**n) - 0.5
        anchor = np.floor(uv).astype(int)
        params[:, 1, 2 * j : 2 * j + 2] = uv - anchor
        y, x = box_indices(anchor, 2)
        w = (
            (1 - np.abs(x - uv[:, 0, None, None]))
            * (1 - np.abs(y - uv[:, 1, None, None]))
            * (1 - abs(n - lod))
        )
        for i, src in enumerate((base, other)):
            k = 121 + 8 * i + 4 * j
            taps = level(src, n)[y % (1024 >> n), x % (1024 >> n)]
            pixels[:, k : k + 4] = taps.reshape(count, 4, 4)
            filtered[i] += np.sum(taps * w[..., None], axis=(1, 2))
    cpu = np.column_stack(
        [
            radiance(filtered[0], view, light),
            radiance(filtered[1], view, light, True),
            ref,
        ]
    )
    return pixels, params.astype("<f4"), cpu


def summarize(cpu, gpu):
    if not np.isfinite(gpu).all() or np.any(gpu < 0) or not np.isfinite(cpu).all():
        raise ValueError("Invalid readback")
    delta = np.max(np.abs(np.log1p(cpu) - np.log1p(gpu)), axis=0)
    if max(delta) > TOL:
        raise ValueError(f"Log response tolerance exceeded {delta}")
    e = (np.log1p(cpu[:, :2]) - np.log1p(cpu[:, 2:])).reshape(SITES, FRAMES, 2)

    def rms(a):
        return np.sqrt(np.mean(a**2, axis=(0, 1)))

    return [*delta, *rms(e), *rms(np.diff(e, axis=1))]


def run(a):
    from playwright.sync_api import sync_playwright

    a.output.mkdir(parents=True, exist_ok=True)

    def encode(v):
        return base64.b64encode(np.concatenate(v).tobytes()).decode()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=a.chromium,
            args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
        )
        page = browser.new_page(offline=True)
        for row in manifest():
            path = a.output / (row["material"] + ".json")
            if path.exists():
                continue
            pair = [f.read_bytes() for f in files(row, a.bakes, a.paired)]
            angles = [f[-1] for f in path_for(row)["frames"]]
            samples, params, cpu = zip(
                *(probes(*pair, angles, lod, k) for lod in LODS for k in KINDS)
            )
            renderer, values = page.evaluate(
                PROGRAM.read_text(),
                [
                    SHADER.read_text(),
                    encode(samples),
                    encode(params),
                    len(cpu) * SITES * FRAMES,
                ],
            )
            gpu = np.array(values).reshape(len(cpu), SITES * FRAMES, 4)
            assert np.all(gpu[:, :, 3] == 1) and "SwiftShader" in renderer
            summaries = [summarize(c, g[:, :3]) for c, g in zip(cpu, gpu)]
            print(row["material"], max(max(s[:3]) for s in summaries), flush=True)
            data = {
                "renderer": renderer,
                "chromium": browser.version,
                "material": row["material"],
                "shader": sha(SHADER),
                "program": sha(PROGRAM),
                "gpu": gpu[:, :, :3].tolist(),
                "cpu": np.array(cpu).tolist(),
            }
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, allow_nan=False))
            tmp.replace(path)
        browser.close()


def report(source, out):
    with out.open("x", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "material",
                "lod",
                "motion",
                "samples",
                "single_max",
                "radial_max",
                "reference_max",
                "single_h",
                "radial_h",
                "single_t",
                "radial_t",
            ]
        )
        for row in manifest():
            m = row["material"]
            data = json.loads((source / (m + ".json")).read_bytes())
            assert (
                data["material"] == m
                and data["shader"] == sha(SHADER)
                and data["program"] == sha(PROGRAM)
            )
            assert "SwiftShader" in data["renderer"]
            cpu, gpu = (np.asarray(data[k]) for k in ("cpu", "gpu"))
            assert cpu.shape == gpu.shape == (len(LODS) * len(KINDS), SITES * FRAMES, 3)
            for j, lod in enumerate(LODS):
                for i, kind in enumerate(KINDS):
                    idx = j * len(KINDS) + i
                    w.writerow(
                        [m, lod, kind, SITES * FRAMES, *summarize(cpu[idx], gpu[idx])]
                    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--bakes", type=Path)
    p.add_argument("--paired", type=Path)
    p.add_argument("--chromium")
    p.add_argument("--report", type=Path)
    a = p.parse_args()
    if a.bakes and a.paired:
        run(a)
    if a.report:
        report(a.output, a.report)
