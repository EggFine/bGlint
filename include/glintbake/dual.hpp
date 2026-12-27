#pragma once
#include <glintbake/bake.hpp>

#include <array>
#include <cstddef>

namespace glintbake {

// In a merged footprint both lobes are identical. Weight belongs to 'first'.
// Errors are RMS log-response residuals on the fit's probes after RGBA8 packing.
struct DualTexel {
    Texel first, second;
    float weight = 0.5f;
    float singleError = 0;
    float storedError = 0;
    bool split() const { return storedError < singleError; }
};

struct DualLevel {
    std::uint32_t width, height;
    std::vector<DualTexel> pixels;
};

struct DualChain {
    // The full-resolution data is normalized once. Its two lobes are identical.
    Level base;
    std::vector<DualLevel> mips; // mips[0] is LOD 1, empty for a 1x1 input.
};

struct DualOptions {
    unsigned threads = 0;
    float minImprovement = 0.10f; // Required relative RMS reduction in [0,1].
    float minErrorDrop = 0.005f;  // Absolute reduction in log(1 + response) RMS.
};

[[nodiscard]] DualChain bakeDual(std::span<const Texel> input, std::uint32_t width,
                                 std::uint32_t height, DualOptions options = {});

// Two RGBA8 array layers in linear space. RG = remapped normal XY,
// B = perceptual roughness, A = mixture weight. Alpha bytes sum to 255.
using PackedPair = std::array<std::array<std::uint8_t, 4>, 2>;
[[nodiscard]] PackedPair packDual(const DualTexel& t);
} // namespace glintbake
