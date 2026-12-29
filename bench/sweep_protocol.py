"""Immutable 2.14 lighting probe schedule and file identities."""

import csv
import hashlib
import json
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    with (DOCS / "v214/manifest.csv").open() as f:
        return list(csv.DictReader(f))


def path_for(row):
    prefix, key = (
        ("v26", "light-flat") if row["cohort"] == "2.6" else ("v211", "light-slab")
    )
    tracks = json.loads((DOCS / prefix / "paths.json").read_bytes())["tracks"]
    return next(x for x in tracks if x["name"] == key)


def variants(row):
    t = path_for(row)
    yield (
        1,
        [
            t,
            dict(t, name="taps", samples=256),
            dict(t, name="reverse", frames=t["frames"][::-1]),
            dict(t, name="static", frames=[t["frames"][7]] * 12),
            dict(t, name="isotropic", af=1),
            dict(t, name="sphere", mesh="sphere"),
        ],
    )
    if row["dense"] == "1":
        for n in (2, 4):
            yield n, [dict(t, name="dense" + str(n))]


def files(row, bakes, paired):
    name = row["material"]
    if row["cohort"] == "2.6":
        paths = [bakes / name / (k + ".ktx2") for k in ("auto", "radial")]
    else:
        paths = [paired / (name + s + ".ktx2") for s in ("", "-second")]
        if sha(paths[0]) == row["radial_sha256"]:
            paths.reverse()
    if list(map(sha, paths)) != [row["single_sha256"], row["radial_sha256"]]:
        raise ValueError("Wrong pair for " + name)
    return paths
