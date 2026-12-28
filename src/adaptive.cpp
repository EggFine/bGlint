#include "sampling.hpp"
#include <glintbake/adaptive.hpp>
#include <utility>

namespace glintbake {
namespace {
using namespace detail;
using Errors = std::array<double, 4>;

// Independent reference for the selection pass. Directly integrate a small
// region instead of keeping the training summed-area tables alive.
double reference(const Packed& p, const Light& ray, double u, double v, double width) {
    auto g = p.levels.front();
    return average(g, u, v, width, [&](double x0, double y0, double x1, double y1) {
        double sum = 0;
        for (auto j = std::size_t(y0); j < y1; ++j) {
            double dy = std::min(y1, double(j + 1)) - std::max(y0, double(j));
            for (auto i = std::size_t(x0); i < x1; ++i) {
                double dx = std::min(x1, double(i + 1)) - std::max(x0, double(i));
                sum += dx * dy * ray.response(p.pixels[j * g.w + i]);
            }
        }
        return sum;
    });
}

struct Evaluator {
    const Packed& p;
    const AdaptiveChain& candidates;
    bool dual, joint;
    Errors residuals(const Light& ray, double u, double v, double lod) const {
        auto lo = std::size_t(lod);
        const auto hi = std::min(lo + 1, p.levels.size() - 1);
        const Filter filter(p.levels[lo], p.levels[hi], lod - lo, u, v);
        const auto s = sample(p, filter);
        const auto n = s.normalRGB();
        double rough = 0;
        Sample a, b, corrected;
        for (unsigned i = 0; i < 8; ++i) {
            const auto tap = filter.taps[i];
            if (tap.weight == 0)
                continue;
            const auto l = i < 4 ? lo : hi;
            const auto k = tap.index - p.levels[l].offset;
            if (l == 0) {
                const auto pixel = p.pixels[k];
                rough += tap.weight * pixel[3];
                if (joint)
                    corrected.add(pixel, tap.weight);
                if (dual) {
                    a.add({pixel[0], pixel[1], pixel[3], 128}, tap.weight);
                    b.add({pixel[0], pixel[1], pixel[3], 127}, tap.weight);
                }
            } else {
                rough += tap.weight * packSingle(candidates.refinedMips[l - 1].pixels[k])[3];
                if (joint)
                    corrected.add(packSingle(candidates.jointMips[l - 1].pixels[k]), tap.weight);
                if (dual) {
                    const auto pair = packDual(candidates.dual.mips[l - 1].pixels[k]);
                    a.add(pair[0], tap.weight);
                    b.add(pair[1], tap.weight);
                }
            }
        }
        const auto ref = std::log1p(reference(p, ray, u, v, std::exp2(lod)));
        const auto error = [&](double signal) { return std::log1p(signal) - ref; };
        return {error(ray.response(n, s.alpha / 255.)), error(ray.response(n, rough / 255.)),
                joint ? error(ray.response(corrected.normalRGB(), corrected.alpha / 255.)) : 0.,
                dual ? error((a.alpha * ray.response(a.normalXY(), a.rgb.z / 255.) +
                              b.alpha * ray.response(b.normalXY(), b.rgb.z / 255.)) /
                             255.)
                     : 0.};
    }
};

double radical(unsigned n, unsigned base) {
    double s = 0, f = 1;
    while (n) {
        f /= base;
        s += f * (n % base);
        n /= base;
    }
    return s;
}

Assessment assess(const Packed& p, const AdaptiveChain& chains, bool dual, bool joint) {
    // These lights, positions and displacements are distinct from both the
    // gradient pass and the camera tracks used in the standalone benchmark.
    const Light lights[] = {{0, 1, 11},     {0, 9, 163},    {0, 15, 67},   {0, 24, 115},
                            {0, 30, 8},     {0, 46, 256},   {36, -32, 52}, {48, -37, 239},
                            {58, -42, 173}, {44, -21, 315}, {62, -30, 75}, {38, 4, 191}};
    Assessment result;
    result.directions = std::size(lights);
    result.pairsPerDirection =
        std::clamp(unsigned(std::min<std::size_t>(p.baseCount, 1536)), 128u, 1536u);
    result.testedDual = dual;
    result.testedJoint = joint;
    const auto count = result.pairsPerDirection;
    const auto base = p.levels.front();
    const auto maxLod = std::min(3.8, double(p.levels.size() - 1));
    const Evaluator eval{p, chains, dual, joint};
    std::array<ProbeScore*, 4> scores{&result.fit, &result.refined, joint ? &result.joint : nullptr,
                                      dual ? &result.dual : nullptr};
    for (const auto& light : lights) {
        Errors rms{}, delta{};
        for (unsigned i = 1; i <= count; ++i) {
            const double u = radical(i, 2), v = radical(i, 3);
            const double lod = maxLod * (.10 + .86 * radical(i, 5));
            const double shift = std::exp2(lod) * .42;
            const double phi = 2 * std::numbers::pi * radical(i, 7);
            const auto a = eval.residuals(light, u, v, lod);
            const auto b = eval.residuals(light, fraction(u + shift * std::cos(phi) / base.w),
                                          fraction(v + shift * std::sin(phi) / base.h),
                                          std::min(maxLod, lod + .12));
            for (unsigned k = 0; k < scores.size(); ++k) {
                rms[k] += square(a[k]) + square(b[k]);
                delta[k] += square(a[k] - b[k]);
            }
        }
        for (unsigned k = 0; k < scores.size(); ++k) {
            if (!scores[k])
                continue;
            rms[k] = std::sqrt(rms[k] / (2 * count));
            delta[k] = std::sqrt(delta[k] / count);
            scores[k]->highlight += rms[k] / result.directions;
            scores[k]->motion += delta[k] / result.directions;
            if (rms[k] > 1.05 * rms[0] + .0003 || delta[k] > 1.05 * delta[0] + .0003)
                ++scores[k]->regressions;
        }
    }
    const auto improves = [](ProbeScore next, ProbeScore prev, double required) {
        return !next.regressions && next.highlight <= prev.highlight && next.motion <= prev.motion &&
               next.highlight + next.motion + .00005 < (1 - required) * (prev.highlight + prev.motion);
    };
    const auto better = improves(result.refined, result.fit, .005);
    result.single = better ? Choice::refine : Choice::fit;
    auto best = better ? result.refined : result.fit;
    // Both single-layer corrections must qualify against fit. Only move
    // the normals if both scores also improve on an accepted roughness fit.
    if (joint && improves(result.joint, result.fit, .005) &&
        (!better || (result.joint.highlight < best.highlight && result.joint.motion < best.motion))) {
        result.single = Choice::joint;
        best = result.joint;
    }
    result.selected = result.single;
    if (dual && improves(result.dual, best, .04))
        result.selected = Choice::dual;
    return result;
}
} // namespace

AdaptiveChain bakeAdaptive(std::span<const Texel> input, std::uint32_t width, std::uint32_t height,
                           AdaptiveOptions options) {
    AdaptiveChain result;
    if (options.allowDual) {
        result.dual = detail::dualWithFit(input, width, height, options.dual, &result.fitMips);
    } else {
        auto levels = bake(input, width, height, {Method::fit, options.dual.threads});
        result.dual.base = std::move(levels.front());
        levels.erase(levels.begin());
        result.fitMips = std::move(levels);
    }
    result.refinedMips = result.fitMips;
    const detail::Packed packed(result.dual.base, result.fitMips);
    if (options.allowJoint)
        result.jointMips = result.fitMips;
    detail::refine(packed, result.refinedMips, options.dual.threads, result.jointMips);
    result.assessment = assess(packed, result, options.allowDual, options.allowJoint);
    return result;
}

std::span<const Level> AdaptiveChain::singleMips(Choice choice) const& {
    if (choice == Choice::fit)
        return fitMips;
    if (choice == Choice::refine)
        return refinedMips;
    if (choice == Choice::joint && assessment.testedJoint)
        return jointMips;
    throw std::invalid_argument("Expected an evaluated single-layer candidate");
}
} // namespace glintbake
