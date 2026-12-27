#include "png.hpp"
#include <algorithm>
#include <lodepng.h>
#include <stdexcept>
#include <string>

namespace glintbake::cli {
namespace {
struct Image {
    unsigned w{}, h{}, depth{};
    std::vector<unsigned char> pixels;

    unsigned maxCode() const { return (1u << depth) - 1; }
    unsigned code(std::size_t pixel, unsigned channel) const {
        const auto k = 4 * pixel + channel;
        // LodePNG's 16-bit output is big endian, including on little-endian hosts.
        return depth == 8 ? pixels[k] : (unsigned(pixels[2 * k]) << 8) | pixels[2 * k + 1];
    }
    float unit(std::size_t pixel, unsigned channel) const {
        return float(code(pixel, channel)) / maxCode();
    }
};
Image read(std::span<const unsigned char> bytes, const std::string& path, std::size_t maxPixels) {
    auto check = [&](unsigned error) {
        if (error)
            throw std::runtime_error(path + ": " + lodepng_error_text(error));
    };
    lodepng::State state;
    Image img;
    check(lodepng_inspect(&img.w, &img.h, &state, bytes.data(), bytes.size()));
    if (std::uint64_t(img.w) * img.h > maxPixels)
        throw std::runtime_error(path + ": PNG exceeds pixel limit");
    img.depth = state.info_png.color.bitdepth;
    if (img.depth != 8 && img.depth != 16)
        throw std::runtime_error(path + ": use 8- or 16-bit PNG channels");
    check(lodepng::decode(img.pixels, img.w, img.h, bytes.data(), bytes.size(), LCT_RGBA, img.depth));
    return img;
}

} // namespace

Level decode(std::span<const unsigned char> normal, std::span<const unsigned char> roughness,
             unsigned channel, bool flip, std::size_t maxPixels) {
    if (channel > 3)
        throw std::invalid_argument("Invalid roughness channel");
    const auto n = read(normal, "Normal", maxPixels), r = read(roughness, "Roughness", maxPixels);
    if (n.w != r.w || n.h != r.h)
        throw std::invalid_argument("Input image dimensions differ");
    Level src{n.w, n.h, {}};
    const auto count = std::size_t(n.w) * n.h;
    src.pixels.reserve(count);
    for (std::size_t i = 0; i < count; ++i) {
        const auto x = 2 * n.unit(i, 0) - 1, y = 2 * n.unit(i, 1) - 1;
        if (n.code(i, 2) < n.maxCode() / 2)
            throw std::invalid_argument(
                "Normal map contains negative Z. Expected RGB tangent normals.");
        const auto z = std::max(0.f, 2 * n.unit(i, 2) - 1);
        src.pixels.push_back({x, flip ? -y : y, z, r.unit(i, channel)});
    }
    return src;
}

} // namespace glintbake::cli
