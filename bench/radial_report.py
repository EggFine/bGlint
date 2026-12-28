"""Verify 0.10 benchmark tables, recompute thresholds and flag high-risk trajectories."""
import argparse
import csv
import math
from pathlib import Path
from radial import FIELDS, HELD, ROOT, names, tracks


def key(row):
    return (row["material"], row["mesh"], int(row["af"]), int(row["light"]), int(row["samples"]))


def table(file, materials, controls=False):
    rows = {}
    expected = {(name, *track) for name in materials for track in tracks(name)}
    with file.open(encoding="utf-8") as stream:
        for r in csv.DictReader(stream):
            k = key(r)
            if k not in expected or k in rows:
                raise ValueError(f"{file}: unexpected or duplicate {k}")
            fields = ("xy_log", "mean_log", "xy_delta", "mean_delta") if controls else FIELDS[6:]
            data = tuple(float(r[x]) for x in fields)
            if not all(math.isfinite(v) and v > 0 for v in data):
                raise ValueError(f"{file}: invalid measurements at {k}")
            rows[k] = data
    if rows.keys() != expected:
        raise ValueError(f"{file}: missing {len(expected - rows.keys())} cases")
    return rows


def summary(title, rows):
    if not rows:
        raise ValueError("Empty set")
    def gain(col):
        return 100 * (1 - sum(v[col+1] for v in rows.values()) / sum(v[col] for v in rows.values()))
    errors = {k: (v[1]/v[0]-1)*100 for k, v in rows.items()}
    worst = max(errors, key=errors.get)
    result = (gain(0), gain(2), sum(r > 0 for r in errors.values()),
              sum(r > 1 for r in errors.values()), errors[worst])
    print(f"{title:18s} {len(rows):3d} {result[0]:+7.2f}% {result[1]:+7.2f}% "
          f"{result[2]:3d} {result[3]:3d} {result[4]:+7.2f}% {' '.join(map(str, worst))}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    d = args.directory
    held = table(d / "held.csv", HELD)
    radial = table(d / "radial.csv", names())
    v9 = table(d / "directional.csv", names())
    ctrl = table(d / "controls.csv", names(), True)
    if set(HELD) & set(names()) or len(set(HELD)) != 8:
        raise ValueError("Invalid holdout")
    for f in ("angles", "sweep"):
        with (ROOT / "docs/v09" / (f + ".csv")).open(encoding="utf-8") as stream:
            for r in csv.DictReader(stream):
                k = key(r)
                target = tuple(r[m] for m in ("auto_log", "directional_log", "auto_delta", "directional_delta"))
                if tuple("%.9f" % v for v in v9[k]) != target:
                    raise ValueError(f"Historical mismatch at {k}")
    if any(v[::2] != v9[k][::2] for k, v in radial.items()):
        raise ValueError("Baseline changed between measurements")
    def group(rows, name):
        return {k:v for k,v in rows.items() if
                {"standard": k[4] == 64 and k[3] in (32, -148),
                 "focus": k[4] == 64 and k[1] == "plane" and k[3] == 32,
                 "reverse": k[4] == 64 and k[3] == -148,
                 "sweep": k[4] == 64 and k[3] not in (32, -148),
                 "dense": k[4] == 256 and k[3] == 32,
                 "risk": k[4] == 256 and k[3] != 32}[name]}
    print("suite                n  log gain  motion  worse >1%   worst and case")
    for i, test in enumerate(("XY", "mean")):
        rows = {k: (v[0], ctrl[k][i], v[2], ctrl[k][i+2]) for k,v in radial.items()}
        summary(test + " reverse", group(rows, "reverse"))
    summary("0.9 standard", group(v9, "standard"))
    summary("0.9 risk dense", group(v9, "risk"))
    s = summary("radial standard", group(radial, "standard"))
    f = summary("radial focus", group(radial, "focus"))
    r = summary("radial reverse", group(radial, "reverse"))
    a = summary("radial sweep", group(radial, "sweep"))
    summary("radial dense", group(radial, "dense"))
    summary("radial risk dense", group(radial, "risk"))
    for name in ("standard", "focus", "reverse", "sweep"):
        summary("held " + name, group(held, name))
    h = summary("held total", held)
    passed = (s[0] >= 8.90 and s[1] >= 1.84 and s[3] <= 5 and s[4] <= 5 and
              f[0] >= 30 and f[2] == 0 and r[0] >= -.5 and a[4] <= 8)
    print("Development targets:", "pass" if passed else "miss")
    print("Holdout guard:", "pass" if min(h[:2]) >= 0 and h[4] <= 5 else "keep manual")
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
