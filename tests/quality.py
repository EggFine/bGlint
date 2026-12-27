"""Cross-check recorded results and wrapped trilinear sampling with independent math."""
import math
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from quality import DIRECT, METHODS, TRACK_NAMES, inventory, repeat_sample
from results import load, summary, table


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
    mats = list(inventory())
    assert len(mats) == len({name for _, name in mats}) == 28
    assert len(tracks) == 112 and len(choices) == 140 and len(cameras) == 336
    for suite, name in mats:
        for m in METHODS:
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


test_periodic()
test_results()
