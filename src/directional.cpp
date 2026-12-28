#include "internal.hpp"
#include <bglint/directional.hpp>

namespace bglint {
namespace {
using namespace detail;

// V and L on the same side of the macro normal, with a 60 degree
// half-vector. Unlike the peak fit, the tail response is monotone here.
// With a = r^4, d(log G denominator)/d(log a) <= 1/2 and the NDF
// denominator contributes 2a/(3+a) <= 1/2. Invert once per output texel.
struct Tail {
    static constexpr double radians = std::numbers::pi / 180;
    const double cv = std::cos(70 * radians), sv = std::sin(70 * radians);
    const double cl = std::cos(50 * radians), sl = std::sin(50 * radians);
    static constexpr double ch = .5, sh = std::numbers::sqrt3 / 2;
    std::array<double, 256> table{};
    Tail() {
        for (unsigned i = 0; i < table.size(); ++i)
            table[i] = std::log1p(View{cv, alpha2(i / 255.)}.response(cl, ch));
    }
    std::uint8_t closest(double target) const {
        // Codes 0..19 collapse to the GGX roughness floor.
        const auto it = std::lower_bound(table.begin() + 19, table.end(), target);
        if (it == table.end())
            return 255;
        auto index = it - table.begin();
        if (index > 19 && target - it[-1] <= *it - target)
            --index;
        return static_cast<std::uint8_t>(index);
    }
    std::uint8_t fit(const Footprint& region, Vec n) const {
        const auto [t, b] = Basis(n);
        std::array<double, 8> energy{};
        region.visit([&](Texel p, double weight) {
            const auto m = normal(p);
            constexpr double k = std::numbers::sqrt2 / 2;
            const double z = n.dot(m), x = t.dot(m), y = b.dot(m);
            const double slopes[]{x, y, -x, -y, (x + y) * k, (y - x) * k, (-x - y) * k, (x - y) * k};
            const double a = alpha2(p.roughness);
            for (unsigned j = 0; j < energy.size(); ++j) {
                const double s = slopes[j];
                const View view{cv * z + sv * s, a};
                energy[j] += weight * view.response(cl * z + sl * s, ch * z + sh * s);
            }
        });
        double target = 0;
        for (double e : energy)
            target += std::log1p(e / region.area());
        return closest(target / energy.size());
    }
};
} // namespace

float directionalRoughness(float nh, float offPeak, float peak) {
    constexpr float lo = std::numbers::sqrt2_v<float> / 2, hi = std::numbers::sqrt3_v<float> / 2;
    const float t = std::clamp((nh - lo) / (hi - lo), 0.f, 1.f);
    return std::lerp(offPeak, peak, t * t * (3 - 2 * t));
}

DirectionalChain makeDirectional(const AdaptiveChain& chain, unsigned threads) {
    if (!chain.assessment.guarded)
        throw std::invalid_argument("Directional packing requires a guarded adaptive chain");
    const auto& src = chain.dual.base;
    const auto peak = chain.singleMips(chain.assessment.single);
    const auto& mean = chain.vmfMips;
    unsigned w = src.width, h = src.height;
    if (!w || !h || std::uint64_t(w) * h != src.pixels.size() ||
        peak.size() + 1 != std::bit_width(std::max(w, h)) || peak.size() != mean.size())
        throw std::invalid_argument("Incomplete directional source");
    DirectionalChain result;
    result.peak = chain.assessment.single;
    result.levels.push_back({w, h, {}});
    auto& raw = result.levels.front().pixels;
    raw.reserve(src.pixels.size());
    for (auto p : src.pixels) {
        auto code = packSingle(p);
        code[2] = code[3];
        raw.push_back(code);
    }
    for (std::size_t j = 0; j < peak.size(); ++j) {
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
        const auto valid = [w, h](const Level& level) {
            return level.width == w && level.height == h && level.pixels.size() == std::size_t(w) * h;
        };
        if (!valid(peak[j]) || !valid(mean[j]))
            throw std::invalid_argument("Mismatched directional levels");
        result.levels.push_back({w, h, std::vector<RGBA8>(std::size_t(w) * h)});
    }
    const Tail solver;
    detail::reduce(src, std::span(result.levels).subspan(1), threads,
                   [&](const Footprint& region, std::size_t j, std::size_t i) {
                       const auto p = mean[j].pixels[i];
                       auto code = packSingle(p);
                       code[2] = solver.fit(region, detail::normal(p));
                       code[3] = packSingle(peak[j].pixels[i])[3];
                       return code;
                   });
    return result;
}

DirectionalChain bakeDirectional(std::span<const Texel> pixels, std::uint32_t width,
                                 std::uint32_t height, unsigned threads) {
    AdaptiveOptions options;
    options.allowDual = false;
    options.dual.threads = threads;
    return makeDirectional(bakeAdaptive(pixels, width, height, options), threads);
}
} // namespace bglint
