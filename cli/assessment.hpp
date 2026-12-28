#pragma once
#include <bglint/compress.hpp>
#include <iomanip>
#include <sstream>
#include <stdexcept>

namespace bglint::cli {
inline const char* name(Choice c) {
    switch (c) {
    case Choice::box:
        return "box";
    case Choice::vmf:
        return "vmf";
    case Choice::fit:
        return "fit";
    case Choice::refine:
        return "refine";
    case Choice::joint:
        return "joint";
    case Choice::dual:
        return "dual";
    }
    throw std::invalid_argument("Unknown selection");
}

// The CLI and Studio expose the same fields and the same precision.
inline std::string assessmentJson(const Assessment& a) {
    std::ostringstream out;
    out << std::setprecision(9) << "{\"selected\":\"" << name(a.selected) << "\",\"single\":\""
        << name(a.single) << "\",\"directions\":" << a.directions
        << ",\"pairs_per_direction\":" << a.pairsPerDirection;
    out << ",\"baseline\":\"" << name(a.baseline) << "\",\"reason\":\""
        << (a.selected == a.baseline     ? "retain_baseline"
            : a.selected == Choice::dual ? "dual_gain"
                                         : "single_gain")
        << "\"";
    const auto score = [&](Choice method, ProbeScore s) {
        out << ",\"" << name(method) << "\":{\"highlight\":" << s.highlight
            << ",\"motion\":" << s.motion << ",\"regressions\":" << s.regressions
            << ",\"worst_increase\":" << s.worstIncrease << ",\"worst_direction\":" << s.worstDirection
            << "}";
    };
    if (a.guarded) {
        score(Choice::box, a.box);
        score(Choice::vmf, a.vmf);
    }
    score(Choice::fit, a.fit);
    score(Choice::refine, a.refined);
    if (a.testedJoint)
        score(Choice::joint, a.joint);
    if (a.testedDual)
        score(Choice::dual, a.dual);
    out << "}";
    return out.str();
}
inline std::string compressedFields(const CompressedChain& chain) {
    std::ostringstream out;
    out << std::setprecision(9) << R"("selected":")" << name(chain.selected) << '"';
    if (chain.angles) {
        const std::string method =
            *chain.angles == DirectionalLayout::radial ? "radial" : "directional";
        out << R"(,"angular_method":")" << method << R"(","layout":")" << method
            << (chain.layout == Layout::bc7 ? "-bc7-v1" : "-xy-bc5-zw-bc7-v1")
            << R"(","optimized_blocks":)" << chain.optimizedBlocks << R"(,"initial_loss":)"
            << chain.initialLoss << R"(,"final_loss":)" << chain.finalLoss;
    }
    if (chain.perceptual) {
        out << R"(,"perceptual":{"proposed_blocks":)" << chain.optimizedBlocks
            << R"(,"applied_blocks":)" << chain.appliedBlocks << R"(,"local_before":)"
            << chain.initialLoss << R"(,"local_proposal":)" << chain.finalLoss << R"(,"accepted":)"
            << std::boolalpha << chain.usedFeedback << "}";
    }
    if (chain.assessment) {
        out << ",\"before_compression\":\"" << name(chain.beforeCompression)
            << "\",\"feedback\":{\"attempted\":" << std::boolalpha << chain.attemptedFeedback
            << ",\"accepted\":" << chain.usedFeedback
            << ",\"initial_highlight\":" << chain.beforeFeedback.highlight
            << ",\"initial_motion\":" << chain.beforeFeedback.motion
            << "},\"assessment\":" << assessmentJson(*chain.assessment);
    }
    return out.str();
}
} // namespace bglint::cli
