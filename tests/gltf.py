"""Cold, warm, partial and incompatible imports through the real bEngine loader."""
import copy
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from scene import fixture, write


def run(mode="fit", *, cache=True, name=None):
    args = [sys.argv[1], write(folder, scene), folder / "cache" if cache else "-", mode]
    if name:
        args.append(folder / name)
    fields = subprocess.check_output(args, text=True).split()
    return tuple(map(int, fields[:5]))


with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp)
    shutil.copyfile(ROOT / "examples/normal.png", folder / "normal.png")
    shutil.copyfile(ROOT / "examples/roughness.png", folder / "mr.png")
    scene = fixture()
    assert run(cache=False)[:4] == (0, 0, 0, 0)
    stock = run("stock", name="stock.ktx2")
    fit = run(name="fit.ktx2")
    assert stock[:2] == fit[:2] == (2, 0)
    assert stock[4] == fit[4] and stock[2] != fit[2] and stock[3] != fit[3]
    assert (folder / "stock.ktx2").read_bytes() != (folder / "fit.ktx2").read_bytes()
    assert run(name="warm.ktx2") == (0, 2, *fit[2:])
    assert (folder / "fit.ktx2").read_bytes() == (folder / "warm.ktx2").read_bytes()
    # One missing file invalidates both sides.
    (folder / "cache" / f"{fit[2]:016x}.btex").unlink()
    assert run() == fit
    vmf = run("vmf", name="vmf.ktx2")
    assert vmf[:2] == (2, 0)
    auto = run("auto", name="auto.ktx2")
    assert auto[:2] == (2, 0) and run("auto") == (0, 2, *auto[2:])
    assert (folder / "auto.ktx2").read_bytes() in [
        (folder / (mode + ".ktx2")).read_bytes() for mode in ("stock", "vmf", "fit")]
    # Multiple materials pointing at one pair still schedule exactly one job.
    second = copy.deepcopy(scene["materials"][0])
    scene["materials"].append(second)
    scene["meshes"][0]["primitives"].append({"attributes": {"POSITION": 0, "TEXCOORD_0": 1},
                                             "material": 1})
    assert run() == (0, 2, *fit[2:])
    second["normalTexture"]["scale"] = 0.5
    assert run() == (0, 2, *stock[2:])
    second["normalTexture"] = {"index": 2}
    scene["textures"].append({"source": 0})
    assert run() == (0, 3, *stock[2:])
    for key, value in (("scale", 0.2), ("texCoord", 1),
                       ("extensions", {"KHR_texture_transform": {"rotation": 0.3}})):
        scene = fixture()
        scene["materials"][0]["normalTexture"][key] = value
        assert run() == (0, 2, *stock[2:])
    scene = fixture()
    scene["materials"][0]["pbrMetallicRoughness"]["roughnessFactor"] = 0.6
    assert run() == (0, 2, *stock[2:])
    scene = fixture()
    scene["samplers"] = [{"wrapS": 33071}]
    scene["textures"][0]["sampler"] = 0
    assert run() == (0, 2, *stock[2:])
    # Even with the same image dimensions, changing a source invalidates both keys.
    scene = fixture()
    shutil.copyfile(folder / "normal.png", folder / "mr.png")
    changed = run()
    assert changed[:2] == (2, 0) and changed[2] != fit[2] and changed[3] != fit[3]
