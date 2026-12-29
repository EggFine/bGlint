"""Kill a real subprocess at checkpoints. Replay recorded readings without a browser."""

import json
import os
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import bglint_verify as v

HISTORY = ROOT / "docs/v29/history"


def exercise(folder, stop=0, partial=False, plan=False):
    docs = [v.snapshot(HISTORY / f"2.{i}.0.json") for i in (6, 7)]
    backend = docs[0]["backend"]
    checks = []
    calls = []
    cache = {c["key"]: c for _, _, _, c in v.records(folder)}
    args = SimpleNamespace(
        batch=folder, repeats=2, resume=folder, plan=plan, browser_error=RuntimeError
    )
    original = Path.replace

    def intercept(self, other):
        if len(calls) == stop and partial:
            os._exit(42)
        result = original(self, other)
        if len(calls) == stop:
            os._exit(42)
        return result

    def measure(page, track, job, device, count):
        calls.append((job["name"], track["name"]))
        runs = deepcopy(record["checks"][0]["runs"])
        for run in runs:
            run["track"] = track["name"]
        return runs

    with (
        patch.object(v, "pair", return_value={"files": True}),
        patch.object(v, "close_pair"),
        patch.object(v, "measure", measure),
        patch.object(Path, "replace", intercept),
    ):
        for doc in docs:
            record = doc["jobs"][0]
            meta = record["binding"]
            job = dict(
                meta,
                name=record["name"],
                bake={"peak_source": meta["peak_source"], "layout": meta["guarded"]},
            )
            t = doc["tracks"][0]
            with patch.object(v, "open_pair", return_value=meta["device"]):
                _, part, _ = v.review(
                    None, backend, args, job, [t, dict(t, name="replicate")], cache
                )
                checks.extend(part)
    if plan:
        assert not calls
        return v.calculate_plan(checks)
    assert [c["status"] for c in checks] == ["exceeded"] * 2 + ["pass"] * 2
    assert sum(not c["reused"] for c in checks) == len(calls)
    return [(c["key"], c["sha256"], c["status"]) for c in checks], len(calls)


def main(work):
    clean = work / "clean"
    clean.mkdir()
    expected, n = exercise(clean)
    assert n == 4
    for k, partial in ((1, False), (2, False), (4, False), (3, True)):
        case = work / f"after-{k}-{int(partial)}"
        case.mkdir()
        proc = subprocess.run(
            [sys.executable, __file__, case, str(k), str(int(partial))], check=False
        )
        assert proc.returncode == 42
        before = {p.name: v.content(p) for p in case.iterdir()}
        missing = 4 - k + int(partial)
        assert exercise(case, plan=True)["measurements"] == [missing, missing]
        assert before == {p.name: v.content(p) for p in case.iterdir()}
        assert exercise(case) == (expected, missing)
        assert exercise(case) == (expected, 0)
        print(k, "partial" if partial else "complete", "remeasured", missing)

    entry = next(clean.glob("*.json"))
    data = json.loads(entry.read_bytes())
    assert "manual_single" not in data and "published" not in data
    entry.write_bytes(b"{")
    assert exercise(clean) == (expected, 1)
    for field in ("backend", "binding", "track", "runs", "repeat", "renderer"):
        bad = deepcopy(data)
        if field == "runs":
            bad["check"]["runs"][0]["frames"][0]["pixels"] += 3
        elif field == "renderer":
            bad["check"]["runs"][0]["renderer"] = "other"
        elif field == "repeat":
            bad["check"]["runs"].pop()
        else:
            bad[field]["changed"] = 1
        # Even self-consistent file and reading hashes cannot replace validation.
        bad["check"]["sha256"] = v.digest(bad["check"]["runs"])
        del bad["checksum"]
        bad["checksum"] = v.digest(bad)
        entry.write_text(json.dumps(bad))
        assert exercise(clean) == (expected, 1), field
    unused = work / "unused"
    v.checkpoint(unused, "key", {}, {}, {}, {"status": "inconclusive"})
    assert not unused.exists()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        exercise(Path(sys.argv[1]), int(sys.argv[2]), bool(int(sys.argv[3])))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            main(Path(tmp))
