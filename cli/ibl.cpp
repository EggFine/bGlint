// Offline validation of specular mip response in actual HDR illumination.
#include "internal.hpp"
#include "ktx2.hpp"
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
// Keep tuning and validation cameras separate. Fit one layout for the
// whole image so no per-pixel branches or extra mask are required.
int selectLighting(const char* output, const Environment& env, const AdaptiveChain& chain,
                   const DirectionalChain& radial, unsigned samples) {
    const auto& src = chain.dual.base;
    const auto tail = chain.singleMips(chain.assessment.single);
    const auto ellipse = bakeAnisotropic(src.pixels, src.width, src.height);
    struct Score {
        double sq = 0, average = 0, truth = 0;
        unsigned values = 0;
        double rms() const { return std::sqrt(sq / values); }
        double bias() const { return std::abs(average - truth) / std::max(truth, 1e-9); }
    };
    std::array<std::array<Score, 3>, 2> scores{};
    const Float3 views[2][3] = {{{0, 0, 1}, {.92f, 0, .39f}, {-.5f, .56f, .66f}},
                                {{.12f, .38f, .92f}, {-.85f, .19f, .49f}, {0, -.97f, .31f}}};
    // Stratified quadrature in source UV bounds limits the cost of coarse mips.
    const std::size_t count = std::min<std::size_t>(4, tail.size());
    for (std::size_t z = 0; z < std::max<std::size_t>(1, count); ++z) {
        const auto lod = count ? 1 + z * (tail.size() - 1) / std::max<std::size_t>(1, count - 1) : 0;
        const auto& level = lod ? tail[lod - 1] : src;
        const auto nx = std::min(level.width, 3u), ny = std::min(level.height, 3u);
        for (unsigned y = 0; y < ny; ++y)
            for (unsigned x = 0; x < nx; ++x) {
                const unsigned ix = unsigned((x + .5) * level.width / nx),
                               iy = unsigned((y + .5) * level.height / ny);
                const auto index = std::size_t(iy) * level.width + ix;
                for (unsigned pass = 0; pass < 2; ++pass)
                    for (auto view : views[pass]) {
                        std::array<double, 3> truth{};
                        for (unsigned j = 0; j < 4; ++j)
                            for (unsigned i = 0; i < 4; ++i) {
                                const auto u =
                                    std::size_t((ix + (i + .5) / 4) * src.width / level.width);
                                const auto v =
                                    std::size_t((iy + (j + .5) / 4) * src.height / level.height);
                                auto r = env.specular(decode(packSingle(src.pixels[v * src.width + u])),
                                                      view, .9f, samples);
                                for (int c = 0; c < 3; ++c)
                                    truth[c] += r[c] / 16.;
                            }
                        const Float3 values[] = {
                            env.specular(decode(packSingle(level.pixels[index])), view, .9f, samples),
                            env.radial(radial.levels[lod].pixels[index], view, .9f, samples),
                            env.ellipse(ellipse[lod].pixels[index], view, .9f, samples)};
                        for (int k = 0; k < 3; ++k)
                            for (int c = 0; c < 3; ++c) {
                                auto& a = scores[pass][k];
                                if (!std::isfinite(values[k][c]) || !std::isfinite(truth[c]))
                                    throw std::overflow_error("HDR response overflow");
                                a.sq += detail::square(std::log1p(values[k][c]) - std::log1p(truth[c]));
                                a.average += values[k][c];
                                a.truth += truth[c];
                                ++a.values;
                            }
                    }
            }
    }
    int best = 0;
    for (int k = 1; k <= 2; ++k) {
        const auto& s = scores[0][k];
        const auto& control = scores[0][0];
        if (s.rms() < scores[0][best].rms() && s.rms() < .99 * control.rms() &&
            s.bias() <= control.bias() + .01)
            best = k;
    }
    const int proposed = best;
    const auto& held = scores[1];
    if (held[best].rms() > held[0].rms() || held[best].bias() > held[0].bias() + .01)
        best = 0;
    if (best == 0)
        cli::write_ktx2(output, cli::SingleView{src, tail});
    else if (best == 1)
        cli::write_ktx2(output, radial);
    else
        cli::write_ktx2(output, ellipse);
    const char* layout[] = {"single", "radial", "ellipse"};
    std::cout << R"({"schema":1,"samples":)" << samples << R"(,"proposed":")" << layout[proposed]
              << R"(","selected":")" << layout[best] << R"(","layers":)" << (best == 2 ? 2 : 1)
              << R"(,"levels_tested":)" << std::max<std::size_t>(1, count);
    for (int pass = 0; pass < 2; ++pass) {
        std::cout << (pass ? R"(,"validation":{)" : R"(,"training":{)");
        for (int k = 0; k < 3; ++k) {
            auto& s = scores[pass][k];
            std::cout << (k ? ",\"" : "\"") << layout[k] << R"(":{"log_rgb":)" << s.rms()
                      << R"(,"relative_bias":)" << s.bias() << R"(,"values":)" << s.values << "}";
        }
        std::cout << "}";
    }
    std::cout << "}\n";
    return 0;
}
} // namespace
int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--version") {
        std::cout << BGLINT_VERSION << '\n';
        return 0;
    }
    if (argc != 4 && argc != 5 && !(argc == 7 && std::string_view(argv[5]) == "--select")) {
        std::cout << "Usage: bglint_ibl normal.png roughness.png light.hdr [samples 64..65536 "
                     "[--select output.ktx2]]\n";
        return argc == 2 && std::string_view(argv[1]) == "--help" ? 0 : 1;
    }
    unsigned samples = 2048;
    if (argc >= 5) {
        auto end = argv[4] + std::string_view(argv[4]).size();
        auto [p, e] = std::from_chars(argv[4], end, samples);
        if (e != std::errc{} || p != end || samples < 64 || samples > 65536)
            throw std::invalid_argument("Invalid samples");
    }
    const auto env = environment(argv[3]);
    const auto src = cli::decode(bytes(argv[1]), bytes(argv[2]), 0, false);
    auto chain = bakeAdaptive(src.pixels, src.width, src.height, {{}, false});
    const auto radial = makeRadial(chain);
    if (argc == 7)
        return selectLighting(argv[6], env, chain, radial, samples);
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
