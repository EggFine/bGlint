#include "ellipse.hpp"

namespace bglint {
using namespace detail;
double anisotropicResponse(AnisotropicTexel p, std::array<float, 3> view, std::array<float, 3> light) {
    const Vec v = directionOf(view), l = directionOf(light), sum = v + l;
    const auto len = sum.length();
    return len > 1e-10 ? Ellipse(p).response(v, l, sum * (1 / len)) : 0;
}
namespace {
constexpr RGBA8 neutral{128, 128, 0, 255};
AnisotropicTexel solve(const Footprint& region, RGBA8 material) {
    AnisotropicTexel best{material, neutral};
    Ellipse mono(best);
    const auto [t, b] = Basis(mono.n);
    // Use tangent-space second moments only to propose an axis. Select
    // the strength against source BRDF samples after UNORM quantization.
    double c = 0, s = 0;
    region.visit([&](Texel p, double w) {
        double x = normal(p).dot(t), y = normal(p).dot(b);
        c += w * (x * x - y * y);
        s += w * 2 * x * y;
    });
    const auto mag = std::hypot(c, s);
    if (mag < 1e-5 * region.area())
        return best;
    constexpr unsigned rays = 16;
    std::array<Vec, rays> half{}, light{};
    std::array<double, rays> target{};
    const auto alpha = mono.ax;
    for (unsigned j = 0; j < rays; ++j) {
        const double a = j * std::numbers::pi / 4;
        const Vec axis = t * std::cos(a) + b * std::sin(a);
        const double theta = std::clamp(std::atan((j < 8 ? .7 : 2.) * alpha), .02, .69);
        half[j] = mono.n * std::cos(theta) + axis * std::sin(theta);
        light[j] = mono.n * std::cos(2 * theta) + axis * std::sin(2 * theta);
    }
    region.visit([&](Texel p, double w) {
        const auto n = normal(p);
        const View v{n.dot(mono.n), alpha2(p.roughness)};
        for (unsigned j = 0; j < rays; ++j)
            target[j] += w * v.response(n.dot(light[j]), n.dot(half[j]));
    });
    for (auto& value : target)
        value = std::log1p(value / region.area());
    auto loss = [&](AnisotropicTexel v) {
        const Ellipse e(v);
        double d = 0;
        for (unsigned j = 0; j < rays; ++j)
            d += square(std::log1p(e.response(mono.n, light[j], half[j])) - target[j]);
        return d;
    };
    double lowest = loss(best);
    for (int strength : {16, 32, 56, 88, 127}) {
        auto code = [&](double v) { return std::uint8_t(128 + std::lround(strength * v / mag)); };
        AnisotropicTexel trial{material, {code(c), code(s), 0, 255}};
        const auto score = loss(trial);
        if (score < lowest) {
            lowest = score;
            best = trial;
        }
    }
    return best;
}
} // namespace
AnisotropicChain bakeAnisotropic(std::span<const Texel> pixels, std::uint32_t w, std::uint32_t h,
                                 unsigned threads) {
    const auto src = normalized(pixels, w, h);
    AnisotropicChain out{{w, h, {}}};
    out.reserve(std::bit_width(std::max(w, h)));
    out.front().pixels.reserve(pixels.size());
    for (auto p : src.pixels)
        out.front().pixels.push_back({packSingle(p), neutral});
    while (w > 1 || h > 1) {
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
        out.emplace_back(w, h, std::vector<AnisotropicTexel>(std::size_t(w) * h));
    }
    reduce(src, std::span(out).subspan(1), threads, [](const Footprint& f, std::size_t, std::size_t) {
        return solve(f, packSingle(filter(f, Method::fit)));
    });
    return out;
}
} // namespace bglint
