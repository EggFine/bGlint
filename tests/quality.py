"""Cross-check recorded results and wrapped trilinear sampling with independent math."""
import math
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from quality import DIRECT, METHODS, TRACK_NAMES, inventory, repeat_sample
from results import load, shader_summary, summary, table


def test_periodic():
    rng = np.random.default_rng(44)
    levels = [rng.random((n, n, 8)) for n in (64, 32, 16, 8)]
    for scale in (0, .6, 1.25, 2.99):
        x = np.arange(-3, 4)*2**scale+.17
        y = np.arange(-2, 2)*2**scale-1.2
        actual = repeat_sample(levels, x, y, scale)

        def expected(i, j, l):
            pixels = levels[l]
            sx, sy = (arr[k]+arr[k+1] for arr, k in [(x, i), (y, j)])
            u, v = sx/(2**(l+1))-.5, sy/(2**(l+1))-.5
            return sum(pixels[b % len(pixels), a % len(pixels)]*(1-abs(v-b))*(1-abs(u-a))
                       for a in (math.floor(u), math.floor(u)+1)
                       for b in (math.floor(v), math.floor(v)+1))

        lo = int(scale)
        for j in range(len(y)-1):
            for i in range(len(x)-1):
                want = expected(i, j, lo)*(1-scale+lo)+expected(i, j, lo+1)*(scale-lo)
                np.testing.assert_allclose(actual[j, i], want, atol=1e-12)


def test_results():
    folder = ROOT / "docs"
    choices, tracks = load(folder)
    cameras = table(folder, "cameras", ("material", "track", "method"))
    original = table(folder, "standalone", ("material", "track", "method"))
    mats = [(s, n) for s, n in inventory() if s != "blind"]
    assert len(mats) == len({name for _, name in mats}) == 28
    assert len(tracks) == 112 and len(choices) == 140 and len(cameras) == 336
    for suite, name in mats:
        for m in ("fit", "refine", "dual", "one", "auto"):
            entry = choices[name, m]
            assert entry["suite"] == suite
            selected = entry["selected"]
            assert selected in DIRECT and (m not in DIRECT or selected == m)
            assert m != "one" or selected != "dual"
            assert float(entry["bake_ms"]) > 0
            assert int(entry["bytes"]) == (11185296 if selected == "dual" else 5592872)
            assert 0 <= int(entry["regressions"]) <= 12
            if m not in DIRECT:
                assert int(entry["regressions"]) == 0
                for field in ("probe_highlight", "probe_motion", "bytes"):
                    assert entry[field] == choices[name, selected][field]
            for tag in TRACK_NAMES:
                assert all(math.isfinite(s) and s >= 0 for s in tracks[name, tag][m])
                if m in DIRECT:
                    assert cameras[name, tag, m]["suite"] == suite
                if suite != "validation" and tag != "sweep" and m in ("fit", "dual"):
                    for field in ("log_rmse", "delta_log_rmse"):
                        assert cameras[name, tag, m][field] == original[name, tag, m][field]
    for m, expected in {"one": (2.85, 76, 8), "refine": (4.53, 94, 18),
                        "dual": (8.39, 59, 53), "auto": (5.38, 84, 8)}.items():
        _, gain, _, wins, losses, _, _ = summary(tracks, m, 0)
        assert (round(gain, 2), wins, losses) == expected
    held = {k: v for k, v in tracks.items() if choices[k[0], "fit"]["suite"] == "validation"}
    assert len(held) == 48 and round(summary(held, "auto", 0)[1], 2) == 4.69


def test_joint():
    old = ROOT / "docs"
    folder = old / "v05"
    choices, tracks = load(folder)
    _, prior = load(old)
    cameras = table(folder, "cameras", ("material", "track", "method"))
    mats = list(inventory())
    assert len(mats) == len({n for _, n in mats}) == 40
    assert len(tracks) == 160 and len(choices) == 240 and len(cameras) == 640
    for suite, name in mats:
        for m in METHODS:
            row = choices[name, m]
            pick = row["selected"]
            assert row["suite"] == suite and pick in DIRECT
            assert pick == m if m in DIRECT else int(row["regressions"]) == 0
            assert m != "one" or pick != "dual"
            assert int(row["bytes"]) == (11185296 if pick == "dual" else 5592872)
            assert math.isfinite(float(row["bake_ms"])) and float(row["bake_ms"]) > 0
            for field in ("probe_highlight", "probe_motion", "bytes", "regressions"):
                assert row[field] == choices[name, pick][field]
            for tag in TRACK_NAMES:
                assert all(math.isfinite(s) and s >= 0 for s in tracks[name, tag][m])
                if m in DIRECT:
                    assert cameras[name, tag, m]["suite"] == suite
                if suite != "blind" and m in ("fit", "refine", "dual"):
                    assert tracks[name, tag][m] == prior[name, tag][m]

    common = {k: tracks[k] for k in prior}
    held = {k: v for k, v in tracks.items() if choices[k[0], "fit"]["suite"] == "blind"}
    assert len(held) == 48 and len(common) == 112
    for rows, gains, counts in [(held, (15.33, 8.25), (47, 1)),
                                (tracks, (9.33, 5.80), (145, 3))]:
        for index, expected in enumerate(gains):
            _, drop, _, wins, losses, _, _ = summary(rows, "auto", index)
            assert round(drop, 2) == expected
            if index == 0:
                assert (wins, losses) == counts
    assert round(summary(tracks, "one", 0)[1], 2) == 7.31
    for m, expected in {"one": (5.31, 90, 2), "joint": (8.75, 104, 8),
                        "auto": (7.84, 98, 2)}.items():
        _, gain, _, wins, losses, _, _ = summary(common, m, 0)
        assert (round(gain, 2), wins, losses) == expected
    for m in ("one", "auto"):
        a = {k: {"fit": prior[k][m], m: v[m]} for k, v in common.items()}
        assert round(summary(a, m, 0)[1], 2) == (2.54 if m == "one" else 2.60)
    # Both readback experiments use identical cameras and sample counts.
    fields = ("material", "method", "lod", "light", "view")
    stable = table(folder, "webgl", fields)
    control = table(folder, "webgl-dot", fields)
    assert len(stable) == 1120 and stable.keys() == control.keys()
    assert all(int(r["samples"]) == 1024 for source in (stable, control) for r in source.values())
    count, rms, peak, _ = shader_summary(folder, "webgl")
    _, old_rms, old_peak, _ = shader_summary(folder, "webgl-dot")
    assert count == 1146880 and 0 < rms < old_rms and 0 < peak < old_peak
    # Current and prior both flag two old views. Keep these counterexamples.
    remaining = {k for k, v in common.items() if v["auto"][0] > v["fit"][0]}
    assert remaining == {("blue_metal_plate", "near"), ("wood_table_001", "sweep")}
    assert all(prior[k]["auto"][0] == common[k]["auto"][0] for k in remaining)


test_periodic()
test_results()
test_joint()
