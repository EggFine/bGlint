#pragma once
#include <bglint/dual.hpp>

namespace bglint {

enum class Choice { fit, refine, dual, joint, box, vmf };

struct ProbeScore {
    double highlight = 0;        // Mean of per-direction RMS log errors.
    double motion = 0;           // Mean per-direction RMS change in the residual.
    unsigned regressions = 0;    // Directions exceeding the tolerance in either metric.
    double worstIncrease = 0;    // Maximum absolute RMS increase vs the baseline.
    unsigned worstDirection = 0; // 1-based, zero when neither metric increased.
};

struct Assessment {
    Choice selected = Choice::fit;
    Choice single = Choice::fit; // Best accepted one-layer choice.
    ProbeScore fit, refined, dual;
    unsigned directions = 0, pairsPerDirection = 0;
    bool testedDual = false;
    ProbeScore joint;
    bool testedJoint = false;
    ProbeScore box, vmf;
    bool guarded = false;
    Choice baseline = Choice::fit;
};

struct AdaptiveOptions {
    DualOptions dual{}; // The worker limit applies to the entire bake.
    bool allowDual = true;
    bool allowJoint = true;
    bool guard = true; // Compare against vMF and include box. Disable for 0.5.
};

struct AdaptiveChain {
    // All candidates share dual.base (LOD 0). Every mip vector starts at LOD 1.
    // dual.mips is empty if allowDual is false or the input is 1x1.
    DualChain dual;
    std::vector<Level> fitMips, refinedMips;
    Assessment assessment;
    std::vector<Level> jointMips, boxMips, vmfMips;

    // Retrieve the single-layer tail for an evaluated choice. Throws
    // std::invalid_argument for a dual or unevaluated choice.
    [[nodiscard]] std::span<const Level> singleMips(Choice choice) const&;
    std::span<const Level> singleMips(Choice) const&& = delete;
};

// Compare complete materials at subpixel positions and fractional LODs after
// RGBA8 packing. Assumes repeat addressing, linear filtering and a +Z surface.
// Probe results estimate relative quality, not a guarantee for unseen cameras.
[[nodiscard]] AdaptiveChain bakeAdaptive(std::span<const Texel> input, std::uint32_t width,
                                         std::uint32_t height, AdaptiveOptions options = {});
} // namespace bglint
