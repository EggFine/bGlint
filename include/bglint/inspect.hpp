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
// Derived from an existing inspection so the 2.0 result type and ABI are unchanged.
struct GuardReasons {
    struct Pass {
        double gain = 0, stability = 0;
        bool accepted = false;
    } passes[2];
    bool legacy, risks, highlight, motion;
    std::size_t worst;
    bool accepted() const {
        return passes[0].accepted && passes[1].accepted && legacy && risks && highlight && motion;
    }
};
[[nodiscard]] GuardReasons explain(const Inspection& report);
// Matched, independent checks after quantization and trilinear filtering.
// A refusal means the caller must export the original single chain and shader.
[[nodiscard]] Inspection inspect(const AdaptiveChain& chain, const DirectionalChain& radial);
// Offline study only. The exported layout remains controlled by inspect().
struct GuardStudy {
    bool fixed = false, supplemental = false;
    unsigned count = 0, risks = 0;
    double gain = 0, stability = 0;
};
// baseline must be the inspection for this pair.
[[nodiscard]] GuardStudy studyGuard(const AdaptiveChain& chain, const DirectionalChain& radial,
                                    const Inspection& baseline);
} // namespace bglint
