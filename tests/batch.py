"""Check batch publishing, pair integrity, content invalidation and worker limits."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

root = Path(__file__).resolve().parents[1]
script = Path(sys.argv[2]) if len(sys.argv) > 2 else root/"tools"/"bglint_batch.py"
cli = Path(sys.argv[1]).resolve()


def run(name, jobs, *, memory=512, success=True, extra=()):
    manifest = folder / "jobs.json"
    manifest.write_text(json.dumps({"schema": 1, "jobs": jobs}), encoding="utf-8")
    dest = folder/name
    result = subprocess.run([sys.executable, script, manifest, "--cli", cli, "--jobs", "3",
                             "--out", dest, "--cache", cache, "--memory-mib", str(memory), *extra],
                            capture_output=True)
    assert result.returncode == (0 if success else 1), (name, result.stdout, result.stderr)
    assert not list(folder.glob(".bglint-*"))
    if not success:
        assert not dest.exists(), name
        return
    report = json.loads((dest/"report.json").read_text(encoding="utf-8"))
    assert 0 < report["estimated_peak_mib"] <= memory
    assert [r["name"] for r in report["jobs"]] == [j["name"] for j in jobs]
    return report["jobs"]


with tempfile.TemporaryDirectory(prefix="bGlint batch ") as path:
    folder = Path(path)
    cache = folder/"cache"
    for file in ["normal.png", "roughness.png"]:
        shutil.copyfile(root/"examples"/file, folder/file)
    a = dict(name="wave", normal="normal.png", roughness="roughness.png")
    b = dict(a, name="pair", format="bc5-bc7", method="radial")
    jobs = [a, b, dict(a, name="copy")]
    cold = run("cold", jobs)
    assert [r["source"] for r in cold] == ["bake", "bake", "reuse"]
    hot = run("hot", jobs, memory=max(r["estimated_mib"] for r in cold))
    assert [r["source"] for r in hot] == ["cache", "cache", "reuse"]
    for item in ["wave", "copy", "pair", "pair-second"]:
        out = item+".ktx2"
        assert (folder/"cold"/out).read_bytes() == (folder/"hot"/out).read_bytes()
    paired = cache/(cold[1]["key"]+".zip")
    with zipfile.ZipFile(paired) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["1"] = b"!" + files["1"][1:]
    with zipfile.ZipFile(paired, "w") as z:
        for n, v in files.items():
            z.writestr(n, v)
    assert run("repair", [b])[0]["source"] == "bake"
    assert run("fixed", [b])[0]["source"] == "cache"
    assert run("flipped", [dict(a, flip_y=True)])[0]["source"] == "bake"
    assert run("mask", [dict(a, islands="roughness.png", padding=0)])[0]["bake"]["schema"] == 4
    for bad in (dict(a, name="../leak"), dict(a, name="WAVE"), dict(a, name="pair-second"),
                dict(a, bad_option=1), dict(a, name="NUL"), dict(a, max_layers=True)):
        run("bad", [a,b,bad], success=False)
    run("limit", [a], memory=1, success=False)
    # Rename without relying on the cache. A broken plane invalidates the whole pair.
    before = folder/"hot"
    (before/"pair-second.ktx2").write_bytes(b"truncated")
    paired.unlink()
    delta = run("delta", [dict(a,name="new"),b,dict(a,name="next",method="vmf")],
                extra=["--previous",before])
    assert [r["source"] for r in delta] == ["previous","bake","bake"]
    assert (folder/"delta/new.ktx2").read_bytes() == (before/"wave.ktx2").read_bytes()
    assert (folder/"delta/pair-second.ktx2").read_bytes() == (folder/"cold/pair-second.ktx2").read_bytes()
    assert (before/"pair-second.ktx2").read_bytes() == b"truncated"
    foreign = cache/("0"*64 + ".zip")
    with zipfile.ZipFile(foreign,"w") as z:
        z.writestr("other","data")
    run("trim",jobs,extra=["--cache-mib","0"])
    assert list(cache.glob("*.zip")) == [foreign]
    run("negative",jobs,extra=["--cache-mib","-1"],success=False)
    run("missing",jobs,extra=["--previous",folder/"none"],success=False)
    (folder/"broken.png").write_bytes((folder/"normal.png").read_bytes()[:26])
    run("broken", [a,dict(b, normal="broken.png")], success=False)
    shutil.copyfile(folder/"normal.png", folder/"roughness.png")
    assert run("changed", [a])[0]["source"] == "bake"
    previous = (folder/"hot"/"report.json").read_bytes()
    result = subprocess.run([sys.executable, script, folder/"jobs.json", "--cli", cli,
                             "--out", folder/"hot"], capture_output=True)
    assert result.returncode == 1 and (folder/"hot"/"report.json").read_bytes() == previous
