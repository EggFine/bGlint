#include "probe.hpp"
#include <bglint/inspect.hpp>
namespace bglint {
GuardReasons explain(const Inspection& s) {
    if (s.probes.size() != 96)
        throw std::invalid_argument("Expected two sets of 48 probes");
    GuardReasons r{};
    double peak = -std::numeric_limits<double>::infinity();
    auto change = [](const double (&v)[2]) { return (v[1] - v[0]) / std::max(.001, v[0]); };
    for (std::size_t i = 0; i < s.probes.size(); ++i) {
        auto& p = r.passes[i / 48];
        const auto& e = s.probes[i];
        const double h = change(e.highlight), m = change(e.motion);
        p.gain -= h;
        p.stability -= m;
        const auto score = std::max(h / .05, m / .08);
        if (score > peak) {
            peak = score;
            r.worst = i;
        }
    }
    for (auto& p : r.passes) {
        p.accepted = p.gain > 0 && p.stability > 0;
        p.gain /= 48;
        p.stability /= 48;
    }
    r.legacy = s.legacy.risky <= 2;
    r.risks = s.risky <= 6;
    r.highlight = s.highlight[1] + 1e-6 < s.highlight[0];
    r.motion = s.motion[1] < s.motion[0];
    return r;
}
static Inspection sampleProbes(const AdaptiveChain& chain, const DirectionalChain& radial, bool extra) {
    using namespace detail;
    Inspection report;
    if (!extra)
        report.legacy = auditRadial(chain, radial);
    const auto& base = chain.dual.base;
    const auto mips = chain.singleMips(chain.assessment.single);
    const Packed original(base, mips);
    if (mips.size() + 1 != std::bit_width(std::max(base.width, base.height)))
        throw std::invalid_argument("Expected the entire mip chain");
    // The original base is the independent reference, never a filtered candidate.
    std::vector<RGBA8> alt;
    alt.reserve(original.pixels.size());
    for (auto& l : radial.levels)
        alt.insert(alt.end(), l.pixels.begin(), l.pixels.end());
    const unsigned count = extra ? 128 : 64;

    for (unsigned pass = extra ? 2u : 0u; pass < (extra ? 3u : 2u); ++pass) {

        for (unsigned aspect : {1u, 4u})
            for (unsigned dir = 0; dir < 4; ++dir)
                for (int side : {-1, 1})
                    for (double target : {.75, 1.75, 3.25}) {
                        Exposure e{};
                        e.aspect = aspect;
                        e.bearing = dir * 90. + (extra ? 45. : pass ? 62. : 28.);
                        e.light = side * (extra ? 49. : pass ? 54. : 43.);
                        e.view = extra ? 66. : pass ? 72. : 61.;
                        e.lod = std::min(double(mips.size()), target);
                        const Light ray(e.view, e.light, e.bearing);
                        const auto l = std::size_t(e.lod);
                        const auto width = std::exp2(e.lod);
                        double worst = -1;
                        for (unsigned i = 1; i <= count; ++i) {
                            const unsigned id = i + pass * count;
                            double prior[2]{};
                            for (int shift = 0; shift < 2; ++shift) {
                                Sample a, b;
                                double truth = 0;
                                double x = fraction(radical(id, 2) + shift * .37 * width / base.width);
                                double y = fraction(radical(id, 3) + shift * .29 * width / base.height);
                                for (unsigned tap = 0; tap < aspect; ++tap) {
                                    const double d = (tap - .5 * (aspect - 1)) * width;
                                    const double u = fraction(x + (id % 2 ? d / base.width : 0));
                                    const double v = fraction(y + (id % 2 ? 0 : d / base.height));
                                    const Filter f(original.levels[l],
                                                   original.levels[std::min(l + 1, mips.size())],
                                                   e.lod - l, u, v);
                                    for (auto t : f.taps) {
                                        a.add(original.pixels[t.index], t.weight / aspect);
                                        b.add(alt[t.index], t.weight / aspect);
                                    }
                                    truth += reference(original, ray, u, v, width) / aspect;
                                }
                                const auto n = b.normalRGB();
                                const auto length = (b.rgb * (1 / 127.5) + Vec{-1, -1, -1}).length();
                                const auto r =
                                    radialRoughness(float(n.dot(ray.h)), float(ray.v.dot(ray.l)),
                                                    float(length), float(b.alpha / 255.));
                                const double f[] = {
                                    std::log1p(ray.response(a.normalRGB(), a.alpha / 255.)) -
                                        std::log1p(truth),
                                    std::log1p(ray.response(n, r)) - std::log1p(truth)};
                                for (int k = 0; k < 2; ++k) {
                                    e.highlight[k] += square(f[k]);
                                    if (shift)
                                        e.motion[k] += square(f[k] - prior[k]);
                                    prior[k] = f[k];
                                }
                                if (std::abs(f[1]) > worst) {
                                    worst = std::abs(f[1]);
                                    e.worstU = x;
                                    e.worstV = y;
                                }
                            }
                        }
                        for (int k = 0; k < 2; ++k) {
                            e.highlight[k] = std::sqrt(e.highlight[k] / (2 * count));
                            e.motion[k] = std::sqrt(e.motion[k] / count);
                            report.highlight[k] += e.highlight[k];
                            report.motion[k] += e.motion[k];
                        }
                        auto change = [](const double (&v)[2]) {
                            return (v[1] - v[0]) / std::max(.001, v[0]);
                        };
                        const auto h = change(e.highlight), m = change(e.motion);

                        if (h > .05 || m > .08)
                            ++report.risky;
                        report.probes.push_back(e);
                    }
    }
    for (int i = 0; i < 2; ++i) {
        report.highlight[i] /= report.probes.size();
        report.motion[i] /= report.probes.size();
    }
    // Require agreement on both disjoint sets, constrain outliers, and
    // do not switch layouts for imperceptibly small numerical differences.
    if (!extra)
        report.radial = explain(report).accepted();
    return report;
}
Inspection inspect(const AdaptiveChain& chain, const DirectionalChain& radial) {
    return sampleProbes(chain, radial, false);
}
GuardStudy studyGuard(const AdaptiveChain& chain, const DirectionalChain& radial,
                      const Inspection& baseline) {
    const auto r = explain(baseline);
    GuardStudy s{};
    s.fixed = s.supplemental = r.accepted();
    const auto& a = r.passes[0];
    const auto& b = r.passes[1];
    // Keep every existing acceptance. Only recheck marginal refusals.
    if (s.fixed || !r.legacy || !r.highlight || !r.motion || baseline.risky > 12 ||
        (a.accepted == b.accepted && baseline.risky <= 6))
        return s;
    s.fixed = a.gain + b.gain > .02 && a.stability + b.stability > 0;
    if (!s.fixed)
        return s;
    auto extra = sampleProbes(chain, radial, true);
    s.count = unsigned(extra.probes.size());
    s.risks = extra.risky;
    s.gain = (extra.highlight[0] - extra.highlight[1]) / std::max(.001, extra.highlight[0]);
    s.stability = (extra.motion[0] - extra.motion[1]) / std::max(.001, extra.motion[0]);
    s.supplemental = s.risks <= 6 && s.gain > .01 && s.stability > 0;
    return s;
}
} // namespace bglint
