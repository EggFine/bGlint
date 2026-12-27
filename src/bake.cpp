#include "internal.hpp"

namespace glintbake {
namespace detail {
Texel filter(const Footprint& region, Method method) {
    Vec sum{};
    double roughness = 0, minR = 1, maxR = 0;
    region.visit([&](Texel p, double w) {
        sum = sum + normal(p) * w;
        roughness += p.roughness * w;
        minR = std::min(minR, double(p.roughness));
        maxR = std::max(maxR, double(p.roughness));
    });
    const double len = sum.length();
    const Vec n = len > 1e-12 * region.area() ? sum * (1 / len) : Vec{0, 0, 1};
    const double rho = std::clamp(len / region.area(), 0.0, 1.0);
    double r = roughness / region.area();
    if (method == Method::vmf && rho < 1 - 1e-7) {
        // Approximate concentration of a von Mises-Fisher distribution.
        const double inv = rho > 0 ? (1 - rho * rho) / (rho * (3 - rho * rho)) : 1;
        r = std::min(1.0, std::sqrt(std::sqrt(square(square(r)) + std::min(0.5 * inv, 0.04))));
    } else if (method == Method::fit && (rho < 1 - 1e-7 || minR != maxR)) {
        r = fit(region, n);
    }
    return texel(n, r);
}

Level normalized(std::span<const Texel> input, std::uint32_t w, std::uint32_t h) {
    if (!w || !h || std::uint64_t(w) * h != input.size())
        throw std::invalid_argument("Image dimensions must match a non-empty pixel buffer");
    Level top{w, h, {}};
    top.pixels.reserve(input.size());
    for (const auto& p : input) {
        const auto n = normal(p);
        const double length = n.length();
        if (!(length > 0 && std::isfinite(length)) || n.z < 0 ||
            !(p.roughness >= 0 && p.roughness <= 1))
            throw std::invalid_argument(
                "Expected finite nonzero upper-hemisphere normals and roughness in [0,1]");
        top.pixels.push_back(texel(n * (1 / length), p.roughness));
    }
    return top;
}
} // namespace detail

std::vector<Level> bake(std::span<const Texel> input, std::uint32_t w, std::uint32_t h,
                        Options options) {
    if (options.method != Method::box && options.method != Method::vmf && options.method != Method::fit)
        throw std::invalid_argument("Unknown filtering method");
    std::vector<Level> levels;
    levels.reserve(std::bit_width(std::max(w, h)));
    levels.push_back(detail::normalized(input, w, h));
    while (w > 1 || h > 1) {
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
        levels.emplace_back(w, h, std::vector<Texel>(std::size_t(w) * h));
    }
    detail::reduce(levels.front(), std::span(levels).subspan(1), options.threads,
                   [method = options.method](const detail::Footprint& region) {
                       return detail::filter(region, method);
                   });
    return levels;
}

} // namespace glintbake
