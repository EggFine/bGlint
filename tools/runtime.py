"""Bundle the standalone reader and the actual shipping shaders without a build dependency."""

from pathlib import Path
import sys


def bundle():
    root = Path(__file__).resolve().parent
    s = (root / "runtime.html").read_text(encoding="utf-8")
    for placeholder, path in (
        ("/* GLSL */", root.parent / "shaders/bglint.glsl"),
        ("/* RUNTIME */", root / "runtime.js"),
    ):
        code = path.read_text(encoding="utf-8")
        if "</script" in code.lower() or s.count(placeholder) != 1:
            raise ValueError(path)
        s = s.replace(placeholder, code)
    return s


if __name__ == "__main__":
    with Path(sys.argv[1]).open("x", encoding="utf-8") as f:
        f.write(bundle())
