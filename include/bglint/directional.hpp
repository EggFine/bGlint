#pragma once
#include <bglint/adaptive.hpp>

namespace bglint {
// One linear RGBA8 lookup. RG = normal XY, B = off-peak roughness,
// A = near-peak roughness. Requires the directional shader, not glintSingle.
struct DirectionalLevel {
    std::uint32_t width, height;
    std::vector<RGBA8> pixels;
};
struct DirectionalChain {
    std::vector<DirectionalLevel> levels; // Including level zero, where B == A.
    Choice peak = Choice::fit;            // The source of A. Neither B nor the layout is auto-selected.
};

// Use a previously baked, guarded chain. Reuses the single-layer choice even if
// the budget allowed dual. The base and the mean normals are shared with vMF.
[[nodiscard]] DirectionalChain makeDirectional(const AdaptiveChain& chain, unsigned threads = 0);
[[nodiscard]] DirectionalChain bakeDirectional(std::span<const Texel> pixels, std::uint32_t width,
                                               std::uint32_t height, unsigned threads = 0);

// Evaluate the same transition as the shader, after texture filtering.
// Pass normalized N.H and perceptual roughnesses in [0,1].
[[nodiscard]] float directionalRoughness(float nh, float offPeak, float peak);
} // namespace bglint
