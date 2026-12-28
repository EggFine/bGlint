#pragma once
#include <bglint/inspect.hpp>
#include <iomanip>
#include <sstream>

namespace bglint::cli {
inline std::string inspectionJson(const Inspection& s) {
    std::ostringstream out;
    auto pair = [&](const double (&v)[2]) { out << '[' << v[0] << ',' << v[1] << ']'; };
    out << std::setprecision(9) << R"({"use_radial":)" << std::boolalpha << s.radial << R"(,"risky":)"
        << s.risky << R"(,"legacy_risky":)" << s.legacy.risky << R"(,"highlight":)";
    pair(s.highlight);
    out << R"(,"motion":)";
    pair(s.motion);
    const auto why = explain(s);
    out << R"(,"passes":[)";
    for (int i = 0; i < 2; ++i) {
        const auto& p = why.passes[i];
        if (i)
            out << ',';
        out << R"({"accepted":)" << p.accepted << R"(,"gain":)" << p.gain << R"(,"stability":)"
            << p.stability << '}';
    }
    out << R"(],"agreement":)" << (why.passes[0].accepted == why.passes[1].accepted)
        << R"(,"worst_probe":)" << why.worst << R"(,"checks":{"legacy":)" << why.legacy
        << R"(,"risks":)" << why.risks << R"(,"highlight":)" << why.highlight << R"(,"motion":)"
        << why.motion << '}';
    out << R"(,"probes":[)";
    bool first = true;
    for (const auto& p : s.probes) {
        if (!first)
            out << ',';
        first = false;
        out << R"({"aspect":)" << p.aspect << R"(,"bearing":)" << p.bearing << R"(,"view":)" << p.view
            << R"(,"light":)" << p.light << R"(,"lod":)" << p.lod << R"(,"highlight":)";
        pair(p.highlight);
        out << R"(,"motion":)";
        pair(p.motion);
        out << R"(,"uv":[)" << p.worstU << ',' << p.worstV << "]}";
    }
    return out.str() + "]}";
}
} // namespace bglint::cli
