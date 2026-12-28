#pragma once
#include "sampling.hpp"
#include <bglint/adaptive.hpp>
namespace bglint::detail {
// Residual slots: fit, refine, joint, dual, box, vMF.
using Errors = std::array<double, 6>;
// Independent reference for the selection pass. Directly integrate a small
// region instead of keeping the training summed-area tables alive.
inline double reference(const Packed& p, const Light& ray, double u, double v, double width) {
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

inline double radical(unsigned n, unsigned base) {
    double s = 0, f = 1;
    while (n) {
        f /= base;
        s += f * (n % base);
        n /= base;
    }
    return s;
}

template <class Evaluate>
Assessment assess(const Packed& p, bool dual, bool joint, bool guard, Evaluate eval) {
    // These lights, positions and displacements are distinct from both the
    // gradient pass and the camera tracks used in the standalone benchmark.
    const Light lights[] = {{0, 1, 11},
                            {0, 9, 163},
                            {0, 15, 67},
                            {0, 24, 115},
                            {0, 30, 8},
                            {0, 46, 256},
                            {36, -32, 52},
                            {48, -37, 239},
                            {58, -42, 173},
                            {44, -21, 315},
                            {62, -30, 75},
                            {38, 4, 191},
                            // Additional azimuths for narrow highlights and grazing views.
                            {0, 23, 53},
                            {0, 29, 214},
                            {0, 34, 299},
                            {0, 19, 326},
                            {52, -34, 108},
                            {56, -33, 285},
                            {60, -41, 150},
                            {64, -39, 61},
                            {70, -56, 135},
                            {73, -57, 233},
                            {67, -46, 341},
                            {77, -65, 24}};
    Assessment result;
    result.guarded = guard;
    result.baseline = guard ? Choice::vmf : Choice::fit;
    result.directions = guard ? std::size(lights) : 12;
    result.pairsPerDirection =
        std::clamp(unsigned(std::min<std::size_t>(p.baseCount, 1536)), 128u, 1536u);
    result.testedDual = dual;
    result.testedJoint = joint;
    const auto count = result.pairsPerDirection;
    const auto base = p.levels.front();
    const auto maxLod = std::min(3.8, double(p.levels.size() - 1));
    std::array<ProbeScore*, 6> scores{&result.fit,
                                      &result.refined,
                                      joint ? &result.joint : nullptr,
                                      dual ? &result.dual : nullptr,
                                      guard ? &result.box : nullptr,
                                      guard ? &result.vmf : nullptr};
    for (unsigned direction = 0; direction < result.directions; ++direction) {
        const auto& light = lights[direction];
        Errors rms{}, delta{};
        for (unsigned i = 1; i <= count; ++i) {
            const double u = radical(i, 2), v = radical(i, 3);
            const double lod = maxLod * (.10 + .86 * radical(i, 5));
            const double shift = std::exp2(lod) * .42;
            const double phi = 2 * std::numbers::pi * radical(i, 7);
            const auto a = eval(light, u, v, lod);
            const auto b =
                eval(light, fraction(u + shift * std::cos(phi) / base.w),
                     fraction(v + shift * std::sin(phi) / base.h), std::min(maxLod, lod + .12));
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
        }
        const unsigned anchor = guard ? 5 : 0;
        for (unsigned k = 0; k < scores.size(); ++k) {
            if (!scores[k])
                continue;
            auto& score = *scores[k];
            score.highlight += rms[k] / result.directions;
            score.motion += delta[k] / result.directions;
            const double change = std::max(rms[k] - rms[anchor], delta[k] - delta[anchor]);
            if (change > score.worstIncrease) {
                score.worstIncrease = change;
                score.worstDirection = direction + 1;
            }
            const double tolerance = guard ? 1.08 : 1.05;
            if (rms[k] > tolerance * rms[anchor] + .0003 ||
                delta[k] > tolerance * delta[anchor] + .0003)
                ++score.regressions;
        }
    }
    const auto improves = [](ProbeScore next, ProbeScore prev, double required) {
        return !next.regressions && next.highlight <= prev.highlight && next.motion <= prev.motion &&
               next.highlight + next.motion + .00005 < (1 - required) * (prev.highlight + prev.motion);
    };
    if (guard) {
        result.single = Choice::vmf;
        auto best = result.vmf;
        // First screen against a deployable baseline. Rank only eligible
        // candidates, so an unsafe intermediate cannot veto a safe one.
        const auto consider = [&](Choice c, const ProbeScore& candidate) {
            if (improves(candidate, result.vmf, .005) &&
                candidate.highlight + candidate.motion < best.highlight + best.motion) {
                result.single = c;
                best = candidate;
            }
        };
        consider(Choice::box, result.box);
        consider(Choice::fit, result.fit);
        consider(Choice::refine, result.refined);
        if (joint)
            consider(Choice::joint, result.joint);
        result.selected = result.single;
        if (dual && improves(result.dual, best, .04))
            result.selected = Choice::dual;
        return result;
    }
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
} // namespace bglint::detail
