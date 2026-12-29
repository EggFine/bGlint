#pragma once
#include "sampling.hpp"

namespace bglint::detail::trial {
// Only the light rotates. In particular, do not rotate the view by changing
// the shared bearing in Light's coplanar constructor.
inline Light adjacent(Light first) {
    constexpr auto a = 16. * std::numbers::pi / 180.;
    const auto l = first.l;
    first.l = {l.x * std::cos(a) - l.y * std::sin(a), l.x * std::sin(a) + l.y * std::cos(a), l.z};
    const auto sum = first.v + first.l;
    first.h = sum * (1. / sum.length());
    return first;
}

// A dark endpoint has zero derivative but can still have a nonzero residual.
// The gradient of the response difference keeps that endpoint's target.
inline Gradient difference(const Sample& s, const Light& a, const Light& b, double ta, double tb,
                           Gradient first) {
    const auto n = s.normalRGB();
    auto endpoint = [&](Gradient g, const Light& ray, double target) {
        if (n.dot(ray.l) <= 0 || n.dot(ray.v) <= 0 || n.dot(ray.h) <= 0)
            g.residual = std::log1p(target);
        if (s.alpha < .075 * 255.)
            g.roughness = 0.;
        return g;
    };
    const auto x = endpoint(first, a, ta);
    const auto y = endpoint(gradient(s, b, tb), b, tb);
    return {y.normal + x.normal * -1., y.roughness - x.roughness, y.residual - x.residual};
}

void apply(const Packed& chain, std::span<Level> tail, unsigned threads, bool enabled);
} // namespace bglint::detail::trial
