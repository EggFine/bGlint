#include "sampling.hpp"
#include <utility>

namespace bglint {
RGBA8 packSingle(Texel p) {
    const auto byte = [](float v) {
        return static_cast<std::uint8_t>(std::lround(255.f * std::clamp(v, 0.f, 1.f)));
    };
    return {byte(.5f + .5f * p.x), byte(.5f + .5f * p.y), byte(.5f + .5f * p.z), byte(p.roughness)};
}

namespace detail {
void validateSize(std::size_t count, std::uint32_t w, std::uint32_t h) {
    if (!w || !h || std::uint64_t(w) * h != count)
        throw std::invalid_argument("Image dimensions must match a non-empty pixel buffer");
}
void normalizePixels(Level& top) {
    for (auto& p : top.pixels) {
        const auto n = normal(p);
        const double length = n.length();
        if (!(length > 0 && std::isfinite(length)) || n.z < 0 ||
            !(p.roughness >= 0 && p.roughness <= 1))
            throw std::invalid_argument(
                "Expected finite nonzero upper-hemisphere normals and roughness in [0,1]");
        p = texel(n * (1 / length), p.roughness);
    }
}
Level normalized(std::span<const Texel> input, std::uint32_t w, std::uint32_t h) {
    validateSize(input.size(), w, h);
    Level top{w, h, {input.begin(), input.end()}};
    normalizePixels(top);
    return top;
}

std::vector<Level> buildMips(const Level& base, Options options) {
    auto w = base.width, h = base.height;
    const bool correct = options.method == Method::refine || options.method == Method::joint;
    if (options.method != Method::box && options.method != Method::vmf &&
        options.method != Method::fit && !correct)
        throw std::invalid_argument("Unknown filtering method");
    std::vector<Level> levels;
    levels.reserve(std::bit_width(std::max(w, h)));
    while (w > 1 || h > 1) {
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
        levels.emplace_back(w, h, std::vector<Texel>(std::size_t(w) * h));
    }
    detail::reduce(base, std::span(levels), options.threads,
                   [method = correct ? Method::fit : options.method](const detail::Footprint& region,
                                                                     std::size_t, std::size_t) {
                       return detail::filter(region, method);
                   });
    if (correct) {
        auto tail = std::span(levels);
        const detail::Packed packed(base, tail);
        if (options.method == Method::joint)
            detail::refine(packed, {}, options.threads, tail);
        else
            detail::refine(packed, tail, options.threads);
    }
    return levels;
}
} // namespace detail

std::vector<Level> bakeOwned(Level input, Options options) {
    detail::validateSize(input.pixels.size(), input.width, input.height);
    detail::normalizePixels(input);
    auto levels = detail::buildMips(input, options);
    levels.insert(levels.begin(), std::move(input));
    return levels;
}

std::vector<Level> bake(std::span<const Texel> input, std::uint32_t w, std::uint32_t h,
                        Options options) {
    detail::validateSize(input.size(), w, h);
    return bakeOwned({w, h, {input.begin(), input.end()}}, options);
}
} // namespace bglint
