#pragma once
#include <glintbake/adaptive.hpp>
#include <iomanip>
#include <sstream>
#include <stdexcept>

namespace glintbake::cli {
inline const char* name(Choice c) {
    switch (c) {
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
    const auto score = [&](Choice method, ProbeScore s) {
        out << ",\"" << name(method) << "\":{\"highlight\":" << s.highlight
            << ",\"motion\":" << s.motion << ",\"regressions\":" << s.regressions << "}";
    };
    score(Choice::fit, a.fit);
    score(Choice::refine, a.refined);
    if (a.testedJoint)
        score(Choice::joint, a.joint);
    if (a.testedDual)
        score(Choice::dual, a.dual);
    out << "}";
    return out.str();
}
} // namespace glintbake::cli
