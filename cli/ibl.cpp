// Offline validation of specular mip response in actual HDR illumination.
#include "internal.hpp"
#include "png.hpp"
#include <bglint/directional.hpp>
#include <bglint/ibl.hpp>
#include <charconv>
#include <fstream>
#include <iostream>
#include <lodepng.h>
#include <sstream>

using namespace bglint;
namespace {
std::vector<unsigned char> bytes(const char* path) {
    std::vector<unsigned char> data;
    if (lodepng::load_file(data, path))
        throw std::runtime_error("Cannot read PNG");
    return data;
}
// Narrow Radiance reader. Only accept standard modern RGBE scanlines.
// Each run must fit entirely in one channel of the current scanline.
Environment environment(const char* path) {
    std::ifstream input(path, std::ios::binary);
    input.exceptions(std::ios::failbit | std::ios::badbit);
    auto line = [&]() {
        std::string text;
        for (int c = input.get(); c != '\n'; c = input.get()) {
            if (c < 0 || text.size() > 4096)
                throw std::invalid_argument("Invalid HDR header");
            if (c != '\r')
                text.push_back(char(c));
        }
        return text;
    };
    const auto sig = line();
    if (sig != "#?RADIANCE" && sig != "#?RGBE")
        throw std::invalid_argument("Expected Radiance HDR");
    bool valid = false;
    for (unsigned i = 0;; ++i) {
        if (i > 128)
            throw std::invalid_argument("Excessive HDR header");
        const auto field = line();
        if (field.empty())
            break;
        if (field == "FORMAT=32-bit_rle_rgbe")
            valid = true;
    }
    std::istringstream size(line());
    std::string y, x, extra;
    unsigned h, w;
    if (!valid || !(size >> y >> h >> x >> w) || size >> extra || y != "-Y" || x != "+X" || w < 8 ||
        w > 16384 || !h || std::uint64_t(w) * h > 32 * 1024 * 1024)
        throw std::invalid_argument("Expected -Y +X RGBE panorama, up to 32M pixels");
    std::vector<Float3> rgb(std::size_t(w) * h);
    std::vector<RGBA8> row(w);
    auto byte = [&]() {
        int c = input.get();
        if (c < 0)
            throw std::invalid_argument("Truncated HDR");
        return unsigned(c);
    };
    for (unsigned j = 0; j < h; ++j) {
        if (byte() != 2 || byte() != 2 || byte() != w / 256 || byte() != w % 256)
            throw std::invalid_argument("Expected RGBE RLE scanline");
        for (unsigned c = 0; c < 4; ++c) {
            unsigned i = 0;
            while (i < w) {
                unsigned code = byte(), len = code > 128 ? code - 128 : code;
                if (!len || len > w - i)
                    throw std::invalid_argument("Invalid RGBE run");
                unsigned value = code > 128 ? byte() : 0;
                for (unsigned k = 0; k < len; ++k)
                    row[i++][c] = std::uint8_t(code > 128 ? value : byte());
            }
        }
        for (unsigned i = 0; i < w; ++i)
            for (unsigned c = 0; c < 3; ++c)
                rgb[std::size_t(j) * w + i][c] =
                    row[i][3] ? std::ldexp(float(row[i][c]), int(row[i][3]) - 136) : 0;
    }
    return Environment(rgb, w, h);
}
Texel decode(RGBA8 p) {
    return {p[0] / 127.5f - 1, p[1] / 127.5f - 1, p[2] / 127.5f - 1, p[3] / 255.f};
}
} // namespace
int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--version") {
        std::cout << BGLINT_VERSION << '\n';
        return 0;
    }
    if (argc != 4 && argc != 5) {
        std::cout << "Usage: bglint_ibl normal.png roughness.png light.hdr [samples 64..65536]\n";
        return argc == 2 && std::string_view(argv[1]) == "--help" ? 0 : 1;
    }
    unsigned samples = 2048;
    if (argc == 5) {
        auto end = argv[4] + std::string_view(argv[4]).size();
        auto [p, e] = std::from_chars(argv[4], end, samples);
        if (e != std::errc{} || p != end || samples < 64 || samples > 65536)
            throw std::invalid_argument("Invalid samples");
    }
    const auto env = environment(argv[3]);
    const auto src = cli::decode(bytes(argv[1]), bytes(argv[2]), 0, false);
    auto chain = bakeAdaptive(src.pixels, src.width, src.height, {{}, false});
    const auto radial = makeRadial(chain);
    const auto mips = chain.singleMips(chain.assessment.single);
    const auto lod = std::min<std::size_t>(2, mips.size());
    const Level& base = chain.dual.base;
    const Level& level = lod ? mips[lod - 1] : base;
    double a = 0, b = 0;
    constexpr float f0 = .9f;
    for (unsigned j = 0; j < 4; ++j)
        for (unsigned i = 0; i < 4; ++i) {
            const unsigned x = (2 * i + 1) * level.width / 8, y = (2 * j + 1) * level.height / 8;
            const auto idx = std::size_t(y) * level.width + x;
            detail::Footprint region{
                base, {x, base.width, level.width}, {y, base.height, level.height}};
            for (Float3 v : {Float3{0, 0, 1}, Float3{.93f, 0, .37f}}) {
                Float3 mean{};
                region.visit([&](Texel t, double weight) {
                    auto ref = env.specular(decode(packSingle(t)), v, f0, samples);
                    for (int c = 0; c < 3; ++c)
                        mean[c] += float(ref[c] * weight / region.area());
                });
                auto regular = env.specular(decode(packSingle(level.pixels[idx])), v, f0, samples);
                auto other = env.radial(radial.levels[lod].pixels[idx], v, f0, samples);
                for (int c = 0; c < 3; ++c) {
                    a += detail::square(std::log1p(regular[c]) - std::log1p(mean[c]));
                    b += detail::square(std::log1p(other[c]) - std::log1p(mean[c]));
                }
            }
        }
    std::cout << R"({"samples":)" << samples << R"(,"lod":)" << lod
              << R"(,"footprints":16,"views":2,"f0":0.9,"auto_log_rgb":)" << std::sqrt(a / 96)
              << R"(,"radial_log_rgb":)" << std::sqrt(b / 96) << "}\n";
} catch (const std::exception& e) {
    std::cerr << "bglint_ibl: " << e.what() << '\n';
    return 1;
}
