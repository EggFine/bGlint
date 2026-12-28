#pragma once
#include <bglint/adaptive.hpp>

namespace bglint {
// One linear RGBA8 lookup. RG = normal XY, B = off-peak roughness,
// A = near-peak roughness. Requires the directional shader, not glintSingle.
struct DirectionalLevel {
    std::uint32_t width, height;
    std::vector<RGBA8> pixels;
};
enum class DirectionalLayout { xy, radial };
struct DirectionalChain {
    std::vector<DirectionalLevel> levels; // Including level zero, where B == A.
    Choice peak = Choice::fit;            // The source of A. The layout is opt-in.
    DirectionalLayout layout = DirectionalLayout::xy;
};

// Use a previously baked, guarded chain. Reuses the single-layer choice even if
// the budget allowed dual. The base and the mean normals are shared with vMF.
[[nodiscard]] DirectionalChain makeDirectional(const AdaptiveChain& chain, unsigned threads = 0);
[[nodiscard]] DirectionalChain bakeDirectional(std::span<const Texel> pixels, std::uint32_t width,
                                               std::uint32_t height, unsigned threads = 0);

struct RadialAudit {
    unsigned directions = 0, risky = 0;
    double worstIncrease = 0; // relative change, only for nontrivial errors
};
// Compare radial and the ordinary single-layer output at matched footprints.
// Diagnostic only. No material or automatic selection is modified.
[[nodiscard]] RadialAudit auditRadial(const AdaptiveChain& source, const DirectionalChain& radial);

// Radial layout preserves the selected XYZ direction. Normal length encodes
// a bounded peak-to-tail roughness drop. Use glintRadial on linear samples.
[[nodiscard]] DirectionalChain makeRadial(const AdaptiveChain& chain, unsigned threads = 0);
[[nodiscard]] DirectionalChain bakeRadial(std::span<const Texel> pixels, std::uint32_t width,
                                          std::uint32_t height, unsigned threads = 0);
[[nodiscard]] float radialRoughness(float nh, float vl, float length, float peak);

// Evaluate the same transition as the shader, after texture filtering.
// Pass normalized N.H and perceptual roughnesses in [0,1].
[[nodiscard]] float directionalRoughness(float nh, float offPeak, float peak);
} // namespace bglint
