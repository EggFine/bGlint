"""Compare an older bGlint CLI with a new build on the same toolchain."""
import argparse
import csv
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

examples = Path(__file__).resolve().parents[1]/"examples"


def payload(file):
    if ktx := shutil.which("ktx"):
        subprocess.run([ktx, "validate", "--warnings-as-errors", file], check=True)
    data = file.read_bytes()
    fmt, _, w, h, depth, layers, faces, levels, compression = struct.unpack_from("<9I", data, 12)
    assert (depth, faces, compression) == (0, 1, 0)
    start, size = struct.unpack_from("<II", data, 48)
    descriptor = data[start:start+size]
    chain = []
    for level in range(levels):
        begin, size, raw = struct.unpack_from("<QQQ", data, 80+24*level)
        assert 0 < raw == size and begin+size <= len(data)
        chain.append(data[begin:begin+size])
    return (fmt, w, h, layers, levels), descriptor, chain


def bake(tool, folder, method, layout, flags):
    folder.mkdir()
    outputs = [folder/"first.ktx2"]
    cmd = [tool.resolve(), examples/"normal.png", examples/"roughness.png", "--method", method,
           "--format", layout, "--threads", "2", "--json", "-o", outputs[0]] + flags
    if layout == "bc5-bc7":
        outputs.append(folder/"second.ktx2")
        cmd += ["--roughness-output", outputs[1]]
    subprocess.check_output(cmd)
    return [payload(file) for file in outputs]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--since-1", action="store_true", help="also check the 1.0 angular layouts and feedback")
    args = parser.parse_args()
    versions = [subprocess.check_output([tool.resolve(), "--version"], text=True).strip()
                for tool in (args.old, args.new)]
    cases = [(method, "rgba8", []) for method in
             ("box", "vmf", "fit", "refine", "joint", "dual", "auto", "directional")]
    cases += [("auto", "rgba8", ["--max-layers", "1"]), ("auto", "bc7", []), ("auto", "bc5-bc7", [])]
    if args.since_1:
        cases += [("radial", "rgba8", [])]
        cases += [(mode, layout, flags) for layout in ("bc7", "bc5-bc7")
                  for mode, flags in (("auto", ["--feedback"]), ("directional", []), ("radial", []))]
    with args.out.open("x", newline="") as f, tempfile.TemporaryDirectory() as tmp:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("old new method layout flags plane vkFormat width height layerCount levels mip_sha256".split())
        for i, case in enumerate(cases):
            old = bake(args.old, Path(tmp)/f"{i}-old", *case)
            new = bake(args.new, Path(tmp)/f"{i}-new", *case)
            if old != new:
                raise ValueError(f"Texture changed for {case}")
            for j, (header, _, chain) in enumerate(new):
                writer.writerow([*versions, *case[:2], " ".join(case[2]), j, *header,
                                 hashlib.sha256(b"".join(chain)).hexdigest()])
    print("Matched", len(cases), "legacy configurations including both BC planes")


if __name__ == "__main__":
    main()
