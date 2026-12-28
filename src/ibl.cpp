#include "ellipse.hpp"
#include <bglint/directional.hpp>
#include <bglint/ibl.hpp>

namespace bglint {
namespace {
using namespace detail;
constexpr double pi = std::numbers::pi;
Vec unit(Vec v) {
    const double len = v.length();
    if (!(len > 0 && std::isfinite(len)))
        throw std::invalid_argument("Expected a nonzero finite direction");
    return v * (1 / len);
}
Vec direction(Float3 p) {
    return unit({p[0], p[1], p[2]});
}
Float3 lookup(std::span<const Float3> pixels, unsigned w, unsigned h, Vec l) {
    if (pixels.empty())
        throw std::invalid_argument("Missing environment pixels");
    const double x = (.5 + std::atan2(l.y, l.x) / (2 * pi)) * w - .5;
    const double y = std::clamp(std::acos(std::clamp(l.z, -1., 1.)) / pi * h - .5, 0., double(h - 1));
    const auto x0 = x < 0 ? w - 1 : unsigned(x);
    const auto x1 = (x0 + 1) % w;
    const auto y0 = unsigned(y), y1 = std::min(y0 + 1, h - 1);
    Float3 result{};
    for (unsigned c = 0; c < 3; ++c) {
        const auto row = [&](std::size_t j) {
            return std::lerp(double(pixels[j * w + x0][c]), double(pixels[j * w + x1][c]),
                             x - std::floor(x));
        };
        result[c] = float(std::lerp(row(y0), row(y1), y - y0));
    }
    return result;
}
double vanDerCorput(unsigned i) {
    double value = 0;
    for (double w = .5; i; i >>= 1, w *= .5)
        if (i & 1)
            value += w;
    return value;
}
Float3 integrate(std::span<const Float3> pixels, unsigned w, unsigned h, Vec n, Vec v, double r,
                 double len, float f0, unsigned count) {
    if (!(r >= 0 && r <= 1 && f0 >= 0 && f0 <= 1 && n.z >= 0 && count && count <= (1u << 22)))
        throw std::invalid_argument("Invalid material, F0 or integration sample count");
    const double nv = n.dot(v);
    if (nv <= 0)
        return {};
    const auto [t, b] = Basis(n);
    const auto a2 = alpha2(r);
    std::array<double, 3> sum{};
    // Hammersley samples of D(H)*N.H. When radial changes roughness, divide
    // by the PDF of the original proposal, not that of the evaluated lobe.
    for (unsigned i = 0; i < count; ++i) {
        const double u = (i + .5) / count, phi = 2 * pi * vanDerCorput(i);
        const double nh = std::sqrt((1 - u) / (1 + (a2 - 1) * u));
        const double st = std::sqrt(std::max(0., 1 - nh * nh));
        const Vec half = n * nh + t * (st * std::cos(phi)) + b * (st * std::sin(phi));
        const double vh = v.dot(half);
        if (vh <= 0)
            continue;
        const Vec l = half * (2 * vh) + v * (-1);
        const double nl = n.dot(l);
        if (nl <= 0)
            continue;
        const auto rough =
            len < 0 ? r : double(radialRoughness(float(nh), float(v.dot(l)), float(len), float(r)));
        const double d = a2 / (pi * square(1 + nh * nh * (a2 - 1)));
        const double fresnel = f0 + (1 - f0) * std::pow(std::max(0., 1 - vh), 5);
        const double weight = View{nv, alpha2(rough)}.response(nl, nh) * fresnel * (4 * vh) / (d * nh);
        const auto env = lookup(pixels, w, h, l);
        for (unsigned c = 0; c < 3; ++c)
            sum[c] += env[c] * weight;
    }
    return {float(sum[0] / count), float(sum[1] / count), float(sum[2] / count)};
}
} // namespace
Environment::Environment(std::span<const Float3> pixels, unsigned width, unsigned height)
    : w(width), h(height) {
    if (!w || !h || std::uint64_t(w) * h != pixels.size())
        throw std::invalid_argument("Wrong environment dimensions");
    for (auto p : pixels)
        for (auto c : p)
            if (!std::isfinite(c) || c < 0)
                throw std::invalid_argument("Expected nonnegative linear radiance");
    data.assign(pixels.begin(), pixels.end());
}
Float3 Environment::sample(Float3 d) const {
    return lookup(data, w, h, direction(d));
}
Float3 Environment::specular(Texel p, Float3 v, float f0, unsigned samples) const {
    return integrate(data, w, h, unit(normal(p)), direction(v), p.roughness, -1, f0, samples);
}
Float3 Environment::radial(RGBA8 p, Float3 v, float f0, unsigned samples) const {
    const Vec n{p[0] / 127.5 - 1, p[1] / 127.5 - 1, p[2] / 127.5 - 1};
    return integrate(data, w, h, unit(n), direction(v), p[3] / 255., n.length(), f0, samples);
}
Float3 Environment::ellipse(AnisotropicTexel material, Float3 view, float f0, unsigned samples) const {
    const detail::Ellipse e(material);
    const auto v = direction(view);
    if (!(f0 >= 0 && f0 <= 1 && samples && samples <= (1u << 22)))
        throw std::invalid_argument("Invalid F0 or integration sample count");
    if (v.dot(e.n) <= 0)
        return {};
    std::array<double, 3> total{};
    for (unsigned i = 0; i < samples; ++i) {
        // Stretch an isotropic GGX slope. The reflected-direction PDF
        // follows by multiplying D(h) N.H by 1 / (4 V.H).
        const double u = (i + .5) / samples, phi = 2 * pi * vanDerCorput(i), r = std::sqrt(u / (1 - u));
        const auto h = unit(e.n + e.t * (r * std::cos(phi) * e.ax) + e.b * (r * std::sin(phi) * e.ay));
        const auto vh = v.dot(h);
        if (vh <= 0)
            continue;
        const auto l = h * (2 * vh) + v * (-1);
        if (l.dot(e.n) <= 0)
            continue;
        const auto f = f0 + (1 - f0) * std::pow(std::max(0., 1 - vh), 5);
        const auto weight = e.response(v, l, h) * f * 4 * vh / (e.density(h) * e.n.dot(h));
        auto rgb = lookup(data, w, this->h, l);
        for (int c = 0; c < 3; ++c)
            total[c] += rgb[c] * weight;
    }
    return {float(total[0] / samples), float(total[1] / samples), float(total[2] / samples)};
}
} // namespace bglint
