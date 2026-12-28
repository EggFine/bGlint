#include "probe.hpp"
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

float radialRoughness(float nh, float vl, float length, float peak) {
    const float t = std::clamp((vl - .5f) / (std::numbers::sqrt3_v<float> / 2 - .5f), 0.f, 1.f);
    const float drop = std::min(peak, .85f * std::clamp(1.f - length, 0.f, .22f));
    return directionalRoughness(nh, peak - drop * t * t * (3 - 2 * t), peak);
}

static DirectionalChain packAngles(const AdaptiveChain& chain, unsigned threads,
                                   DirectionalLayout layout) {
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
    result.layout = layout;
    result.levels.push_back({w, h, {}});
    auto& raw = result.levels.front().pixels;
    raw.reserve(src.pixels.size());
    for (auto p : src.pixels) {
        auto code = packSingle(p);
        if (layout == DirectionalLayout::xy)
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
                       auto code = packSingle(peak[j].pixels[i]);
                       const auto tail = solver.fit(region, detail::normal(p));
                       if (layout == DirectionalLayout::xy) {
                           auto xy = packSingle(p);
                           return RGBA8{xy[0], xy[1], tail, code[3]};
                       }
                       // Scale about 127.5 in UNORM space. Integer rounding keeps
                       // the WASM and native encoders identical at half steps.
                       const int drop = std::clamp(int(code[3]) - tail, 0, 102);
                       for (int c = 0; c < 3; ++c)
                           code[c] =
                               std::uint8_t((2 * code[c] * (255 - drop) + 255 * drop + 255) / 510);
                       return code;
                   });
    return result;
}

DirectionalChain makeDirectional(const AdaptiveChain& chain, unsigned threads) {
    return packAngles(chain, threads, DirectionalLayout::xy);
}
DirectionalChain makeRadial(const AdaptiveChain& chain, unsigned threads) {
    return packAngles(chain, threads, DirectionalLayout::radial);
}
DirectionalChain bakeRadial(std::span<const Texel> pixels, std::uint32_t width, std::uint32_t height,
                            unsigned threads) {
    AdaptiveOptions options;
    options.allowDual = false;
    options.dual.threads = threads;
    return makeRadial(bakeAdaptive(pixels, width, height, options), threads);
}

DirectionalChain bakeDirectional(std::span<const Texel> pixels, std::uint32_t width,
                                 std::uint32_t height, unsigned threads) {
    AdaptiveOptions options;
    options.allowDual = false;
    options.dual.threads = threads;
    return makeDirectional(bakeAdaptive(pixels, width, height, options), threads);
}
RadialAudit auditRadial(const AdaptiveChain& source, const DirectionalChain& radial) {
    using namespace detail;
    const auto& base = source.dual.base;
    const auto mips = source.singleMips(source.assessment.single);
    if (radial.layout != DirectionalLayout::radial || radial.peak != source.assessment.single ||
        radial.levels.size() != mips.size() + 1 || !base.width || !base.height)
        throw std::invalid_argument("Expected matching radial and single-layer chains");
    unsigned w = base.width, h = base.height;
    std::vector<RGBA8> codes;
    for (std::size_t j = 0; j < radial.levels.size(); ++j) {
        const auto& level = radial.levels[j];
        const auto& other = j ? mips[j - 1] : base;
        if (other.width != w || other.height != h || level.width != w || level.height != h ||
            level.pixels.size() != other.pixels.size() || level.pixels.size() != std::uint64_t(w) * h)
            throw std::invalid_argument("Invalid radial audit dimensions");
        codes.insert(codes.end(), level.pixels.begin(), level.pixels.end());
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
    }
    const Packed original(base, mips);
    RadialAudit result;
    // Two view/light separations, four bearings and two footprint aspects.
    // Average taps in the packed domain, with source GGX integrated independently.
    for (int aspect : {1, 4})
        for (double bearing : {17., 107., 197., 287.})
            for (double angle : {51., -43.}) {
                const Light ray(68., angle, bearing);
                double a = 0, b = 0;
                for (unsigned i = 1; i <= 128; ++i) {
                    const double lod = std::min(3.5, double(mips.size())) * (.2 + .8 * radical(i, 5));
                    const std::size_t index = std::size_t(lod);
                    const double width = std::exp2(lod);
                    Sample left, right;
                    double truth = 0;
                    for (int j = 0; j < aspect; ++j) {
                        const double offset = (j - .5 * (aspect - 1)) * width;
                        const double u = fraction(radical(i, 2) + (i % 2 ? offset / base.width : 0));
                        const double v = fraction(radical(i, 3) + (i % 2 ? 0 : offset / base.height));
                        const Filter filter(original.levels[index],
                                            original.levels[std::min(index + 1, mips.size())],
                                            lod - index, u, v);
                        for (auto tap : filter.taps) {
                            left.add(original.pixels[tap.index], tap.weight / aspect);
                            right.add(codes[tap.index], tap.weight / aspect);
                        }
                        truth += reference(original, ray, u, v, width) / aspect;
                    }
                    const Vec n = right.normalRGB();
                    const double len = (right.rgb * (1 / 127.5) + Vec{-1, -1, -1}).length();
                    const auto r = radialRoughness(float(n.dot(ray.h)), float(ray.v.dot(ray.l)),
                                                   float(len), float(right.alpha / 255.));
                    a += square(std::log1p(ray.response(left.normalRGB(), left.alpha / 255.)) -
                                std::log1p(truth));
                    b += square(std::log1p(ray.response(n, r)) - std::log1p(truth));
                }
                ++result.directions;
                const double before = std::sqrt(a / 128), after = std::sqrt(b / 128);
                if (after > before + 1e-5) {
                    result.worstIncrease =
                        std::max(result.worstIncrease, (after - before) / std::max(1e-5, before));
                    if (after > 1.01 * before)
                        ++result.risky;
                }
            }
    return result;
}
} // namespace bglint
