"""Offline protocol, constrained byte, routing, bootstrap and stopping-rule regressions."""

from pathlib import Path
import csv
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from holdout_report import ARMS, check, cohort, interval, read, schedule, summarize
from limit_signal import CAP, mip, constrain


def codec():
    # Test every peak code, with both signs and with no shortening in a separate arm.
    peaks = np.arange(256, dtype=np.uint8)
    single = np.column_stack(
        [np.full(256, 255, dtype=np.uint8), peaks, 255 - peaks, peaks]
    )
    original = single.copy()
    data = single.copy()
    data[:, :3] = 128
    assert mip(single, data) == 256
    assert np.array_equal(data[:, 3], peaks) and np.array_equal(original, single)
    for i, p in enumerate(single.tolist()):
        scale = 1 - int(i * CAP) / 255
        for channel in range(3):
            assert (
                abs(int(data[i, channel]) - (127.5 + (p[channel] - 127.5) * scale))
                < 0.500001
            )
    assert mip(single, data) == 0
    assert mip(single, original) == 0 and np.array_equal(single, original)
    mismatch = data.copy()
    mismatch[2, 3] = 3
    try:
        mip(single, mismatch)
    except ValueError:
        pass
    else:
        raise AssertionError("Changed peak accepted")


def container(cli):
    import subprocess
    import struct

    with tempfile.TemporaryDirectory() as tmp:
        src, rad, out = [
            Path(tmp) / (k + ".ktx2") for k in ("single", "radial", "bounded")
        ]
        base = ROOT / "examples"
        subprocess.run(
            [
                cli,
                base / "normal.png",
                base / "roughness.png",
                "--method",
                "guarded",
                "--json",
                "--comparison-output",
                rad,
                "-o",
                src,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        if b"(radial-xyz-peak-v1)" in src.read_bytes()[:2048]:
            src, rad = rad, src
        raw = rad.read_bytes()
        result = constrain(src, rad, out)
        assert result["width"] == 128 and result["bytes"] == len(raw)
        compiled = out.read_bytes()
        (n,) = struct.unpack_from("<I", raw, 40)
        for i in range(n):
            offset, length, _ = struct.unpack_from("<QQQ", raw, 80 + i * 24)
            if i == 0:
                assert raw[offset:] == compiled[offset:]
            else:
                assert (
                    raw[offset + 3 : offset + length : 4]
                    == compiled[offset + 3 : offset + length : 4]
                )
        assert raw[:offset] == compiled[:offset]
        for a, b in [(rad, src), (rad, rad), (src, src)]:
            try:
                constrain(a, b, Path(tmp) / "invalid")
            except ValueError:
                pass
            else:
                raise AssertionError("Wrong layouts accepted")


def population():
    inputs = cohort()
    new = set(inputs)
    hashes = {h for t in inputs.values() for h in t.values()}
    for file in (ROOT / "bench").glob("*.txt"):
        if file.name == "validation211.txt":
            continue
        for row in file.read_text().splitlines():
            parts = row.split()
            if len(parts) >= 2:
                assert (
                    parts[0].removesuffix("_nor_gl.png") not in new
                    and parts[1] not in hashes
                )
    assert len(schedule()) == 12
    assert interval(range(41)) == [1, 39]


def public():
    folder = ROOT / "docs/v211"
    with (folder / "measures.csv").open() as f:
        data = list(csv.DictReader(f))
    results = summarize(data)
    assert results == read(folder / "results.json")
    for kind, metrics in results["by_motion"].items():
        rows = [r for r in data if kind == "all" or r["motion"] == kind]
        assert len(rows) == (288 if kind == "all" else 96)
        for arm in ARMS:
            fails = sum(
                any(
                    float(r[arm + "_" + m]) > 1.01 * float(r["single_" + m])
                    for m in ("h", "t")
                )
                for r in rows
            )
            assert metrics[arm]["exceeded"] == fails
    assert all(results["gates"].values()) == (results["decision"] == "opt-in review")
    for wrong in [
        data[:-1],
        [data[1], *data[1:]],
        [dict(data[0], project_t="nan"), *data[1:]],
        [dict(data[0], override=1 - int(data[0]["override"])), *data[1:]],
    ]:
        try:
            check(wrong)
        except AssertionError:
            pass
        else:
            raise AssertionError("Invalid population accepted")
    print("Recomputed 288 paired paths and 10,000 whole-material bootstrap draws")


if __name__ == "__main__":
    codec()
    population()
    if len(sys.argv) > 1:
        container(Path(sys.argv[1]).resolve())
    public()
