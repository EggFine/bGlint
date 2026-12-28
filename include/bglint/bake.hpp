#pragma once

#include <array>
#include <cstdint>
#include <span>
#include <vector>

namespace bglint {

// Tangent space, positive Z hemisphere. Roughness is perceptual, alpha = r^2.
struct Texel {
    float x = 0, y = 0, z = 1;
    float roughness = 0.5f;
};

// Encode a normalized texel for linear RGBA8 (RGB normal and A roughness).
using RGBA8 = std::array<std::uint8_t, 4>;
[[nodiscard]] RGBA8 packSingle(Texel p);

struct Level {
    std::uint32_t width, height;
    std::vector<Texel> pixels; // row-major, top left first
};

// refine corrects the fitted roughness. joint also adjusts the direction
// of the filtered normal. Both use the packed, trilinear repeat sampler.
enum class Method { box, vmf, fit, refine, joint };

struct Options {
    Method method = Method::fit;
    unsigned threads = 0; // 0 selects hardware concurrency. Use 1 in an existing job.
};

// Copies the input, normalizing its normals, and returns all levels including 1x1.
// Throws std::invalid_argument for invalid dimensions, normals or roughness.
// No I/O, renderer context, process globals or third-party dependencies required.
[[nodiscard]] std::vector<Level> bake(std::span<const Texel> pixels, std::uint32_t width,
                                      std::uint32_t height, Options options = {});

// Pass std::move(level) to normalize in place and transfer its buffer to mip zero.
// Same input contract and output as bake(). The caller may discard the moved-from image.
[[nodiscard]] std::vector<Level> bakeOwned(Level input, Options options = {});

} // namespace bglint
