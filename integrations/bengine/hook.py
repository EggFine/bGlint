"""Build-tree only. Exercise bEngine's loader with a test-controlled opt-in."""
import sys
from pathlib import Path


def before(text, anchor, addition):
    if text.count(anchor) != 1:
        raise RuntimeError(f"Unsupported bEngine loader, expected one {anchor!r}")
    return text.replace(anchor, addition + anchor)


def instrument(text):
    text = before(text, 'namespace be {', '''#include <glintbake/bengine.hpp>
extern std::optional<glintbake::bengine::Settings> testBakeOptions;

''')
    text = before(text, '        std::vector<uint64_t> keys(jobs.size());', '''\
        if (cook && !skin && testBakeOptions) {
            glintbake::bengine::cookPairs(scene.mesh, [&](size_t i) {
                const auto& job = jobs.at(i);
                if (size_t(job.index) != i) throw std::logic_error("Reordered glTF jobs");
                return imageBytes(root, *job.texture->image);
            }, decodePixels, *testBakeOptions);
        }
''')
    return before(text, '            const auto bytes = imageBytes(root, *job.texture->image);', '''\
            if (t.format != TextureFormat::RGBA8) {
                report();
                return;
            }
''')


if __name__ == "__main__":
    src, dst = map(Path, sys.argv[1:])
    if src.resolve() == dst.resolve():
        raise ValueError("Use a separate, generated output file")
    dst.write_text(instrument(src.read_text(encoding="utf-8")), encoding="utf-8")
