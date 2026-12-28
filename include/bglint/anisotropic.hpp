#pragma once
#include <bglint/bake.hpp>
namespace bglint {
// Two layers, linear UNORM. XYZ + roughness, then a signed double-angle
// vector in RG. Neutral (128,128) is exactly isotropic.
struct AnisotropicTexel {
    RGBA8 material, stretch;
};
struct AnisotropicLevel {
    std::uint32_t width, height;
    std::vector<AnisotropicTexel> pixels;
};
using AnisotropicChain = std::vector<AnisotropicLevel>;
[[nodiscard]] AnisotropicChain bakeAnisotropic(std::span<const Texel> input, std::uint32_t width,
                                               std::uint32_t height, unsigned threads = 0);
[[nodiscard]] double anisotropicResponse(AnisotropicTexel p, std::array<float, 3> view,
                                         std::array<float, 3> light);
} // namespace bglint
