"""Experimental single-pass constraint applied only to a copy of a paired RGBA8 chain."""

import argparse
import hashlib
import json
from math import sqrt
from pathlib import Path
import struct
from time import perf_counter

import numpy as np

# With ideal unit input and no filtering the corrected GGX width r^2
# retains at least 90% of its original value, even at full angular weight.
# Quantization and directional cancellation after filtering can violate it.
CAP = (1.0 - sqrt(0.90)) / 0.85


def mip(single, radial):
    if not np.array_equal(single[:, 3], radial[:, 3]):
        raise ValueError("Mismatched peak roughness")
    p = single[:, :3].astype(np.int32)
    v = radial[:, :3].astype(np.int32)
    cap = np.floor(CAP * single[:, 3].astype(np.float64)).astype(np.int32)[:, None]

    def sq(a):
        return ((2 * a - 255) ** 2).sum(axis=1)

    limit = (2 * p * (255 - cap) + 255 * cap + 255) // 510
    mask = sq(v) < sq(limit)
    radial[mask, :3] = limit[mask]
    return int(mask.sum())


def constrain(single, radial, destination):
    """Preserve the KTX2 metadata, level zero, peak channel and sampler contract."""
    start = perf_counter()
    data = bytearray(radial.read_bytes())
    source = single.read_bytes()
    headers = []
    for raw in (source, data):
        fmt, size, w, h, depth, layers, faces, n, comp = struct.unpack_from(
            "<9I", raw, 12
        )
        if (fmt, size, depth, layers, faces, comp) != (37, 1, 0, 0, 1, 0) or n != max(
            w, h
        ).bit_length():
            raise ValueError("Expected uncompressed RGBA8 single-layer chains")
        headers.append((w, h, n))
    if (
        headers[0] != headers[1]
        or b"(radial-xyz-peak-v1)" not in data[:2048]
        or b"(radial-xyz-peak-v1)" in source[:2048]
    ):
        raise ValueError("Invalid radial/single pair")
    changed = 0
    for level in range(n):
        count = max(1, w >> level) * max(1, h >> level)
        arrays = []
        for raw in (source, data):
            offset, length, uncompressed = struct.unpack_from(
                "<QQQ", raw, 80 + 24 * level
            )
            if (
                length != 4 * count
                or uncompressed != length
                or offset < 80 + 24 * n
                or offset + length > len(raw)
            ):
                raise ValueError("Unexpected level index")
            arrays.append(
                np.frombuffer(raw, dtype=np.uint8, count=length, offset=offset).reshape(
                    count, 4
                )
            )
        if level == 0:
            if not np.array_equal(*arrays):
                raise ValueError("Different source level")
            continue
        for k in range(0, count, 65536):
            changed += mip(*[x[k : k + 65536] for x in arrays])
    processed = perf_counter()
    with destination.open("xb") as f:
        f.write(data)
    done = perf_counter()
    return dict(
        width=w,
        height=h,
        changed=changed,
        bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        read_compute_ms=1000 * (processed - start),
        total_ms=1000 * (done - start),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("single", "radial", "out"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    print(json.dumps(constrain(a.single, a.radial, a.out)))
