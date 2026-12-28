#pragma once
#include <bglint/bake.hpp>
namespace bglint {
// Chebyshev radius for glintAtlasLod's bounded, per-level line of bilinear taps.
[[nodiscard]] unsigned atlasPadding(unsigned taps);
enum class AtlasStop { complete, mixedFootprint, overlappingPadding };
struct AtlasOptions {
    Method method = Method::fit; // fit, box, vmf only
    unsigned padding = 1;        // Chebyshev radius in texels of each level
    unsigned threads = 0;
};
struct AtlasChain {
    std::vector<Level> levels;
    AtlasStop stop = AtlasStop::complete;
};
// Zero labels are unused texels and may contain invalid material data.
// Positive labels identify UV charts. Set clamp addressing and max LOD to
// levels.size()-1. A footprint or gutter collision ends the chain early.
[[nodiscard]] AtlasChain bakeAtlas(std::span<const Texel> pixels, std::span<const std::uint16_t> labels,
                                   std::uint32_t width, std::uint32_t height,
                                   AtlasOptions options = {});
} // namespace bglint
