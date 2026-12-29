"""Exercise a failed 2.16 upgrade against an existing 2.12 example release.

Requires a published waves example, its previous SDK, and local Chromium.
Only the copied example in a temporary directory is damaged.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from bglint_verify import content, snapshot


def tree(root):
    return {
        f.relative_to(root).as_posix(): content(f)
        for f in sorted(root.rglob("*"))
        if f.is_file()
    }


def exercise(a, work):
    previous = snapshot(a.release)
    assert previous["published"] and [j["name"] for j in previous["jobs"]] == ["waves"]
    saved = tree(a.release)
    pair = work / "pairs"
    subprocess.run(
        [
            sys.executable,
            ROOT / "tools/bglint_batch.py",
            ROOT / "examples/verify.json",
            "--cli",
            a.cli,
            "--out",
            pair,
        ],
        check=True,
    )
    tool = [sys.executable, ROOT / "tools/bglint_verify.py"]
    base = [
        *tool,
        pair,
        "--software",
        "--chromium",
        a.chromium,
        "--html",
        a.html,
        "--paths",
        ROOT / "examples/motion.json",
        "--previous",
        a.release,
        "--resume",
        work / "cache",
    ]
    plan = json.loads(subprocess.check_output([*base, "--plan", "--offline"]))
    assert plan["measurements"] == [3, 3] and not (work / "cache").exists()
    check = [*base, "--policy", "block", "--single", "waves", "--baseline", a.release]
    broken = pair / "waves-second.ktx2"
    original = broken.read_bytes()
    broken.write_bytes(original[:50])
    aborted = work / "failed"
    assert subprocess.run([*check, "--out", aborted], check=False).returncode == 2
    failure = snapshot(aborted)
    assert not failure["published"] and not (aborted / "release").exists()
    assert failure["jobs"][0]["status"] == "inconclusive"
    assert tree(a.release) == saved
    # Restore an independent copy and check its manifest before use.
    rollback = work / "restored"
    shutil.copytree(a.release / "release", rollback)
    assert tree(rollback) == tree(a.release / "release")
    before = json.loads((rollback / "layouts.json").read_bytes())["waves.ktx2"]
    assert before["texture"] == content(rollback / "waves.ktx2")
    broken.write_bytes(original)
    current = work / "current"
    subprocess.run([*check, "--out", current], check=True)
    doc = snapshot(current)
    assert doc["published"] and doc["backend"]["cli"] != previous["backend"]["cli"]
    assert doc["backend"]["studio"] != previous["backend"]["studio"]
    assert len(doc["jobs"][0]["checks"]) == 3 and all(
        not c["reused"] for c in doc["jobs"][0]["checks"]
    )
    assert (
        doc["jobs"][0]["layout"] == before["layout"]
        and doc["jobs"][0]["decoder"] == before["decoder"]
    )
    for old_tool, report, tag in (
        (a.verifier, current, "read-new"),
        (tool[-1], a.release, "read-old"),
    ):
        out = work / tag
        subprocess.run(
            [sys.executable, old_tool, report, "--summarize", "--out", out], check=True
        )
        assert (out / "report.html").is_file() and not (out / "release").exists()
    assert tree(a.release) == saved
    a.out.mkdir(parents=True)
    for source, name in (
        (a.release, "previous"),
        (aborted, "failed"),
        (current, "current"),
    ):
        shutil.copyfile(source / "report.json", a.out / (name + ".json"))
    result = {
        "previous": tree(rollback),
        "restored": tree(rollback) == tree(a.release / "release"),
        "blocked": not failure["published"],
        "unchanged": tree(a.release) == saved,
        "plan": plan["measurements"],
        "remeasured": len(doc["jobs"][0]["checks"]),
        "cross_read": True,
        "versions": [
            subprocess.check_output([x, "--version"], text=True).strip()
            for x in (a.verifier.with_name(a.cli.name), a.cli)
        ],
    }
    (a.out / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("release", "verifier", "cli", "html", "out"):
        p.add_argument(k, type=Path)
    p.add_argument("--chromium", required=True)
    if not __debug__:
        p.error("Enable Python assertions")
    with tempfile.TemporaryDirectory() as tmp:
        exercise(p.parse_args(), Path(tmp))
