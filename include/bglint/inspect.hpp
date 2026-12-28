#pragma once
#include <bglint/directional.hpp>

namespace bglint {
struct Exposure {
    unsigned aspect;
    double bearing, view, light, lod;
    double highlight[2], motion[2]; // standard single and radial
    double worstU, worstV;
};
struct Inspection {
    std::vector<Exposure> probes;
    RadialAudit legacy{};
    bool radial = false;
    unsigned risky = 0;
    double highlight[2]{}, motion[2]{};
};
// Matched, independent checks after quantization and trilinear filtering.
// A refusal means the caller must export the original single chain and shader.
[[nodiscard]] Inspection inspect(const AdaptiveChain& chain, const DirectionalChain& radial);
} // namespace bglint
