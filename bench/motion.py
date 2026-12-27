"""Evaluate bEngine BC5/BC7 readbacks against an area integral of level-zero shading."""
import argparse
import csv
from pathlib import Path
import struct

import numpy as np

# Polar angles of V and L about the surface normal, then azimuth of their plane.
TRACKS = {"near": (0, 7, 0), "off": (0, 26, 37), "oblique": (55, -36, 123)}
METHODS = ("stock", "vmf", "fit", "auto")
FRAMES, WIDTH, HEIGHT = 96, 112, 96


def levels(path):
    raw = path.read_bytes()
    if raw[:12] != b"\xabKTX 20\xbb\r\n\x1a\n":
        raise ValueError(f"Expected KTX2 at {path}")
    fmt, step, w, h, d, layers, faces, count, compression = struct.unpack_from("<9I", raw, 12)
    if (fmt, step, d, layers, faces, compression) != (37, 1, 0, 0, 1, 0) or \
            (w, h, count) != (1024, 1024, 11):
        raise ValueError(f"Expected the full RGBA8 chain at {path}")
    chain = []
    for i in range(count):
        offset, size, decoded = struct.unpack_from("<3Q", raw, 80 + 24*i)
        if size != w*h*4 or decoded != size:
            raise ValueError(f"Bad level {i}")
        pixels = np.frombuffer(raw, dtype="u1", count=size, offset=offset).reshape(h, w, 4)
        # Ignore the diagnostic Z. Reconstruct it only after filtering XY.
        chain.append(pixels[:, :, [0, 1, 3]].astype(np.float64) / 255)
        w, h = max(1, w//2), max(1, h//2)
    return chain


def shade(xyr, track):
    """Direct specular term with unit Fresnel and bEngine's numerical clamps."""
    x, y, rough = xyr.transpose(2, 0, 1)
    x, y = 2*x-1, 2*y-1
    z = np.sqrt(np.maximum(0, 1-x*x-y*y))
    inv = 1 / np.sqrt(x*x+y*y+z*z)
    v, light, phi = np.deg2rad(track)
    tangent = x*np.cos(phi) + y*np.sin(phi)

    def dot(angle):
        return np.clip(inv * (tangent*np.sin(angle)+z*np.cos(angle)), 0, 1)

    nv, nl, nh = np.maximum(.001, dot(v)), dot(light), dot((light+v)/2)
    a2 = np.clip(rough, .075, 1)**4
    d = 1 + nh*nh*(a2-1)
    mask = nl*np.sqrt(nv*nv*(1-a2)+a2) + nv*np.sqrt(nl*nl*(1-a2)+a2)
    return .5 * nl * a2 / (np.maximum(mask, 1e-5) * np.maximum(d*d, 1e-6))


def integral(light):
    return np.pad(light.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))


def bilinear(image, x, y):
    h, w = image.shape[:2]
    if x.min() < 0 or x.max() > w-1 or y.min() < 0 or y.max() > h-1:
        raise ValueError("Camera left the supported image region")
    ix, iy = x.astype(int), y.astype(int)
    dx, dy = (x-ix)[None, :], (y-iy)[:, None]
    if image.ndim == 3:
        dx, dy = dx[:, :, None], dy[:, :, None]
    x0, y0 = ix[None, :], iy[:, None]
    x1, y1 = np.minimum(x0+1, w-1), np.minimum(y0+1, h-1)
    row0 = image[y0, x0]*(1-dx) + image[y0, x1]*dx
    row1 = image[y1, x0]*(1-dx) + image[y1, x1]*dx
    return row0*(1-dy) + row1*dy


def reference(prefix, x, y):
    # Bilinear interpolation of the prefix sum integrates piecewise-constant
    # source radiance exactly even when a pixel covers fractional source texels.
    corners = bilinear(prefix, x, y)
    return np.maximum(0, np.diff(np.diff(corners, axis=0), axis=1) / np.outer(np.diff(y), np.diff(x)))


def trilinear(chain, x, y, lod):
    lo = int(lod)
    fraction = lod - lo

    def sample(i):
        return bilinear(chain[i], (x[1:]+x[:-1])/(2**(i+1))-.5,
                        (y[1:]+y[:-1])/(2**(i+1))-.5)

    return sample(lo)*(1-fraction) + sample(lo+1)*fraction


def camera(i):
    t = i/(FRAMES-1)
    lod = .5 + 2.5*t
    x = 512 + 30*np.sin(2*np.pi*t) + (np.arange(WIDTH+1)-WIDTH/2)*2**lod
    y = 512 + 25*np.cos(2*np.pi*t) + (np.arange(HEIGHT+1)-HEIGHT/2)*2**lod
    return x, y, lod


def render(chains, track):
    prefix = integral(shade(chains[0][0], track))
    stack = np.empty((FRAMES, 1+len(chains), HEIGHT, WIDTH))
    for i in range(FRAMES):
        x, y, lod = camera(i)
        stack[i, 0] = reference(prefix, x, y)
        for j, chain in enumerate(chains, 1):
            stack[i, j] = shade(trilinear(chain, x, y, lod), track)
    if not np.isfinite(stack).all():
        raise ArithmeticError("Non-finite radiance")
    return stack


def metrics(stack):
    # Differentiate the residual so actual changes in reference light do not
    # count as instability. Both errors use log1p, prior to display mapping.
    residual = np.log1p(stack[:, 1:]) - np.log1p(stack[:, :1])

    def rms(a):
        return np.sqrt(np.mean(a**2, axis=(0, 2, 3)))

    return rms(residual), rms(np.diff(residual, axis=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Output directory from imports.py")
    parser.add_argument("--linear", action="store_true", help="Save float32 frame stacks as .npy")
    args = parser.parse_args()
    with (args.folder / "imports.csv").open() as stream:
        names = sorted({r["material"] for r in csv.DictReader(stream)})
    scores = []
    with (args.folder / "motion.csv").open("w", newline="") as stream:
        out = csv.writer(stream, lineterminator="\n")
        out.writerow(("material", "track", "method", "log_rmse", "delta_log_rmse"))
        for name in names:
            folder = args.folder / name
            chains = [levels(folder / (m+".ktx2")) for m in METHODS]
            if any(not np.array_equal(chains[0][0], chain[0]) for chain in chains[1:]):
                raise ValueError(f"Different level zero for {name}")
            for label, track in TRACKS.items():
                stack = render(chains, track)
                if args.linear:
                    np.save(folder / (label+".npy"), stack.astype("f4"), allow_pickle=False)
                a, b = metrics(stack)
                scores.append([a, b])
                for m, e, d in zip(METHODS, a, b):
                    out.writerow((name, label, m, f"{e:.8f}", f"{d:.8f}"))
                print(name, label, a.round(5), b.round(5), flush=True)
    results = np.array(scores)
    print("Mean of track RMSEs", results.mean(axis=0))
    print("Tracks beating stock", (results < results[:, :, :1]).sum(axis=0))


if __name__ == "__main__":
    main()
