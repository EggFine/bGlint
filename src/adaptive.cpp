#include "probe.hpp"
#include <bglint/adaptive.hpp>
#include <utility>

namespace bglint {
namespace {
using namespace detail;
struct Evaluator {
    const Packed& p;
    const AdaptiveChain& candidates;
    bool dual, joint, guard;
    Errors operator()(const Light& ray, double u, double v, double lod) const {
        auto lo = std::size_t(lod);
        const auto hi = std::min(lo + 1, p.levels.size() - 1);
        const Filter filter(p.levels[lo], p.levels[hi], lod - lo, u, v);
        const auto s = sample(p, filter);
        const auto n = s.normalRGB();
        double rough = 0, box = 0, vmf = 0;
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
                if (guard) {
                    box += tap.weight * pixel[3];
                    vmf += tap.weight * pixel[3];
                }
                if (joint)
                    corrected.add(pixel, tap.weight);
                if (dual) {
                    a.add({pixel[0], pixel[1], pixel[3], 128}, tap.weight);
                    b.add({pixel[0], pixel[1], pixel[3], 127}, tap.weight);
                }
            } else {
                rough += tap.weight * packSingle(candidates.refinedMips[l - 1].pixels[k])[3];
                if (guard) {
                    // Box, vMF and fit all use the normalized mean normal.
                    box += tap.weight * packSingle(candidates.boxMips[l - 1].pixels[k])[3];
                    vmf += tap.weight * packSingle(candidates.vmfMips[l - 1].pixels[k])[3];
                }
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
        return {error(ray.response(n, s.alpha / 255.)),
                error(ray.response(n, rough / 255.)),
                joint ? error(ray.response(corrected.normalRGB(), corrected.alpha / 255.)) : 0.,
                dual ? error((a.alpha * ray.response(a.normalXY(), a.rgb.z / 255.) +
                              b.alpha * ray.response(b.normalXY(), b.rgb.z / 255.)) /
                             255.)
                     : 0.,
                guard ? error(ray.response(n, box / 255.)) : 0.,
                guard ? error(ray.response(n, vmf / 255.)) : 0.};
    }
};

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
    if (options.guard) {
        const auto tail = [&](Method method) {
            auto chain = bake(input, width, height, {method, options.dual.threads});
            chain.erase(chain.begin());
            return chain;
        };
        result.boxMips = tail(Method::box);
        result.vmfMips = tail(Method::vmf);
    }
    result.assessment =
        detail::assess(packed, options.allowDual, options.allowJoint, options.guard,
                       Evaluator{packed, result, options.allowDual, options.allowJoint, options.guard});
    return result;
}

std::span<const Level> AdaptiveChain::singleMips(Choice choice) const& {
    if (choice == Choice::box && assessment.guarded)
        return boxMips;
    if (choice == Choice::vmf && assessment.guarded)
        return vmfMips;
    if (choice == Choice::fit)
        return fitMips;
    if (choice == Choice::refine)
        return refinedMips;
    if (choice == Choice::joint && assessment.testedJoint)
        return jointMips;
    throw std::invalid_argument("Expected an evaluated single-layer candidate");
}
} // namespace bglint
