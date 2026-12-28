#pragma once
#include "sampling.hpp"
#include <bglint/anisotropic.hpp>

namespace bglint::detail {
inline Vec directionOf(std::array<float, 3> d) {
    Vec v{d[0], d[1], d[2]};
    double len = v.length();
    if (!(len > 0 && std::isfinite(len)))
        throw std::invalid_argument("Expected a finite nonzero direction");
    return v * (1 / len);
}
struct Ellipse {
    Vec n, t, b;
    double ax, ay;
    explicit Ellipse(AnisotropicTexel p) {
        Sample s;
        s.add(p.material, 1);
        n = s.normalRGB();
        n.z = std::max(0., n.z);
        const auto mag = n.length();
        n = mag > 1e-8 ? n * (1 / mag) : Vec{0, 0, 1};
        const Basis basis(n);
        const double c = (int(p.stretch[0]) - 128) / 127., d = (int(p.stretch[1]) - 128) / 127.;
        const auto angle = .5 * std::atan2(d, c);
        t = basis.tangent * std::cos(angle) + basis.bitangent * std::sin(angle);
        b = basis.bitangent * std::cos(angle) + basis.tangent * (-std::sin(angle));
        const double alpha = std::sqrt(alpha2(p.material[3] / 255.));
        const auto ratio = std::exp(std::min(1., std::hypot(c, d)) * std::log(3.));
        ax = std::min(1., alpha * ratio);
        ay = std::max(.075 * .075, alpha / ratio);
    }
    double projected(Vec v) const {
        return std::sqrt(square(v.dot(n)) + square(v.dot(t) * ax) + square(v.dot(b) * ay));
    }
    double density(Vec h) const {
        const double d = square(h.dot(t) / ax) + square(h.dot(b) / ay) + square(h.dot(n));
        return 1 / (std::numbers::pi * ax * ay * d * d);
    }
    double response(Vec v, Vec l, Vec h) const {
        const double nl = n.dot(l), nv = n.dot(v);
        if (nl <= 0 || nv <= 0 || n.dot(h) <= 0)
            return 0;
        return .5 * nl * density(h) / (nl * projected(v) + nv * projected(l));
    }
};
} // namespace bglint::detail
