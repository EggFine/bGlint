#pragma once
#include <bglint/anisotropic.hpp>

namespace bglint {
using Float3 = std::array<float, 3>;

// CPU reference for linear RGB lat-long panoramas. +Z is up, +X maps
// to the central meridian, +Y to u=.75. Top row faces the north pole.
class Environment {
  public:
    Environment(std::span<const Float3> pixels, std::uint32_t width, std::uint32_t height);
    [[nodiscard]] Float3 sample(Float3 direction) const;
    // Specular only, height-correlated GGX with scalar Schlick F0.
    // Input directions need not be normalized. No display transform.
    [[nodiscard]] Float3 specular(Texel surface, Float3 view, float f0 = 1.f,
                                  unsigned samples = 4096) const;
    [[nodiscard]] Float3 ellipse(AnisotropicTexel material, Float3 view, float f0 = 1.f,
                                 unsigned samples = 4096) const;
    [[nodiscard]] Float3 radial(RGBA8 packed, Float3 view, float f0 = 1.f,
                                unsigned samples = 4096) const;

  private:
    std::uint32_t w, h;
    std::vector<Float3> data;
};
} // namespace bglint
