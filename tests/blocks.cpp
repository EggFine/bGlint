#include "blocks.hpp"
#include <algorithm>
#include <fstream>
#include <iostream>
#include <stdexcept>
using namespace bglint;
namespace {
void require(bool condition, const char* message) {
    if (!condition)
        throw std::runtime_error(message);
}
void vectors() {
    // A block starting with the upper endpoint exercises BC7's fix-up inversion.
    detail::Tile p{};
    for (unsigned i = 0; i < 16; ++i)
        p[i].fill(i % 2 ? 0 : 255);
    auto bits = detail::encodeBC7(p);
    require((bits[0] & 127) == 64 && detail::decodeBC7(bits) == p, "BC7 endpoints or mode");
    auto xy = detail::encodeBC5(p);
    detail::Tile out{};
    detail::decodeBC5(xy, out);
    for (unsigned i = 0; i < 16; ++i)
        require(out[i][0] == p[i][0] && out[i][1] == p[i][1], "BC5 endpoints");
    for (unsigned x = 0; x < 256; ++x) {
        for (auto& q : p)
            q.fill(std::uint8_t(x));
        require(detail::decodeBC7(detail::encodeBC7(p)) == p, "BC7 shared parity");
        detail::decodeBC5(detail::encodeBC5(p), out);
        for (auto q : out)
            require(q[0] == x && q[1] == x, "BC5 constant");
    }
    const auto rejects = [](BlockLevel level) {
        try {
            (void)decodeBlocks(level, Layout::bc7);
        } catch (const std::invalid_argument&) {
            return;
        }
        throw std::runtime_error("Invalid compressed level accepted");
    };
    rejects({4, 4, {}, {}});
    rejects({0, 4, {}, {}});
    rejects({4, 4, {Block{}}, {}});
    rejects({5, 4, {bits}, {}});
    rejects({4, 4, {bits}, {xy}});
}
std::vector<Texel> input(unsigned w, unsigned h) {
    std::vector<Texel> p;
    for (unsigned i = 0; i < w * h; ++i)
        p.push_back({float(int(i * 13 % 37) - 18) / 32, float(int(i * 7 % 41) - 20) / 37, .9f,
                     float(i * 43 % 157 + 50) / 255});
    return p;
}
void exercise(unsigned w, unsigned h, Layout layout) {
    const auto data = input(w, h);
    auto a = bakeCompressed(data, w, h, {layout, 1});
    auto b = bakeCompressed(data, w, h, {layout, 4});
    const auto trial = bakeCompressed(data, w, h, {layout, 1, {}, true});
    require(trial.selected == a.selected && trial.levels[0].primary == a.levels[0].primary &&
                trial.levels[0].roughness == a.levels[0].roughness &&
                (!trial.usedFeedback || trial.attemptedFeedback),
            "Feedback changed base or method");
    require(a.assessment->guarded && !a.assessment->testedDual &&
                a.assessment->baseline == Choice::vmf && a.selected == b.selected &&
                a.assessment->selected == a.selected,
            "Wrong block assessment");
    require(a.levels.size() == b.levels.size(), "Nondeterministic chain");
    for (std::size_t i = 0; i < a.levels.size(); ++i) {
        const auto& l = a.levels[i];
        require(l.width == w && l.height == h && l.primary.size() == ((w + 3) / 4) * ((h + 3) / 4),
                "Bad block count");
        require(l.primary == b.levels[i].primary && l.roughness == b.levels[i].roughness,
                "Nondeterministic encoding");
        require(decodeBlocks(l, layout).size() == w * h, "Did not trim partial blocks");
        if (w == 1 && h == 1)
            require(i + 1 == a.levels.size(), "Extra mip");
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
    }
    require(a.levels.back().width == 1 && a.levels.back().height == 1, "Missing 1x1");
}
// Optional deterministic bitstream for cross-checking an external decoder.
void fixture(const char* path) {
    std::ofstream f(path, std::ios::binary);
    f.exceptions(std::ios::failbit | std::ios::badbit);
    unsigned seed = 17;
    for (unsigned block = 0; block < 256; ++block) {
        detail::Tile src{};
        for (auto& pixel : src)
            for (auto& chan : pixel) {
                seed = 1664525u * seed + 1013904223u;
                chan = std::uint8_t(seed >> 24);
            }
        const auto a = detail::encodeBC5(src), b = detail::encodeBC7(src);
        const auto dec = decodeBlocks({4, 4, {a}, {b}}, Layout::bc5_bc7);
        const auto rgba = decodeBlocks({4, 4, {b}, {}}, Layout::bc7);
        f.write(reinterpret_cast<const char*>(a.data()), 16);
        f.write(reinterpret_cast<const char*>(b.data()), 16);
        f.write(reinterpret_cast<const char*>(dec.data()), 64);
        f.write(reinterpret_cast<const char*>(rgba.data()), 64);
    }
}
} // namespace
int main(int argc, char** argv) try {
    if (argc == 2) {
        fixture(argv[1]);
        return 0;
    }
    vectors();
    for (auto layout : {Layout::bc5_bc7, Layout::bc7}) {
        std::vector<Texel> src;
        for (int i = 0; i < 17 * 9; ++i)
            src.push_back({float(i % 5 - 2) * .2f, .15f, 1.f, .2f + .06f * (i % 12)});
        const auto adaptive = bakeAdaptive(src, 17, 9);
        for (const auto& input : {makeRadial(adaptive), makeDirectional(adaptive)}) {
            const auto compressed = compressAngles(input, layout, 1);
            const auto threaded = compressAngles(input, layout, 4);
            require(compressed.finalLoss <= compressed.initialLoss && compressed.angles == input.layout,
                    "Angle loss");
            for (std::size_t i = 0; i < compressed.levels.size(); ++i) {
                const auto& level = compressed.levels[i];
                auto pixels = decodeAngleBlocks(level, layout);
                require(pixels.size() == input.levels[i].pixels.size(), "Angle size");
                require(level.primary == threaded.levels[i].primary &&
                            level.roughness == threaded.levels[i].roughness,
                        "Angle determinism");
                if (layout == Layout::bc5_bc7) {
                    auto zw = detail::decodeBC7(level.roughness[0]);
                    require(pixels[0][2] == zw[0][0] && pixels[0][3] == zw[0][1], "Angle swizzle");
                }
            }
        }
        exercise(1, 1, layout);
        exercise(1, 9, layout);
        exercise(7, 5, layout);
        exercise(129, 131, layout);
    }
    std::cout << "Block checks passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
