"""Small analytic checks on the CPU camera reference, independent of any assets."""
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
import motion as m


def check_integral():
    light = np.array([[1., 2., 4.], [5., 7., 11.]])
    x = np.array([0, .25, 1.3, 3.])
    y = np.array([0., .7, 1.5, 2.0])
    expected = np.zeros((len(y)-1, len(x)-1))
    for j, row in enumerate(expected):
        for i in range(len(row)):
            for (v, u), value in np.ndenumerate(light):
                dx = max(0., min(u+1, x[i+1])-max(u, x[i]))
                dy = max(0., min(v+1, y[j+1])-max(v, y[j]))
                row[i] += dx*dy*value / ((x[i+1]-x[i])*(y[j+1]-y[j]))
    np.testing.assert_allclose(m.reference(m.integral(light), x, y), expected, atol=1e-12)


def check_shader():
    xyr = np.array([[[.5, .5, 1.], [.5, .5, .5], [.5, .5, 0]]])
    values = m.shade(xyr, (0, 0, 0))
    np.testing.assert_allclose(values, [[.25, 4., .25*.075**4/1e-6]], atol=1e-10)
    # Halfway between two levels the channels, not the shaded signals, interpolate.
    chain = [np.zeros((8, 8, 3)), np.ones((4, 4, 3))]
    edges = np.array([1., 3., 5.])
    np.testing.assert_allclose(m.trilinear(chain, edges, edges, .5), .5)


def check_residual():
    reference = np.arange(24, dtype=float).reshape(3, 1, 2, 4)
    prediction = np.expm1(np.log1p(reference) + .25)
    a, b = m.metrics(np.concatenate((reference, prediction, reference), axis=1))
    np.testing.assert_allclose(a, [.25, 0], atol=1e-12)
    np.testing.assert_allclose(b, [0, 0], atol=1e-12)


check_integral()
check_shader()
check_residual()
