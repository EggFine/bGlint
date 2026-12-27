#pragma once

#include <cstdint>
#include <span>
#include <vector>

namespace glintbake {

// Tangent space, positive Z hemisphere. Roughness is perceptual, alpha = r^2.
struct Texel {
    float x = 0, y = 0, z = 1;
    float roughness = 0.5f;
};

struct Level {
    std::uint32_t width, height;
    std::vector<Texel> pixels; // row-major, top left first
};

enum class Method { box, vmf, fit };

struct Options {
    Method method = Method::fit;
    unsigned threads = 0; // 0 selects hardware concurrency. Use 1 in an existing job.
};

// Copies the input, normalizing its normals, and returns all levels including 1x1.
// Throws std::invalid_argument for invalid dimensions, normals or roughness.
// No I/O, renderer context, process globals or third-party dependencies required.
[[nodiscard]] std::vector<Level> bake(std::span<const Texel> pixels, std::uint32_t width,
                                      std::uint32_t height, Options options = {});

} // namespace glintbake
