#include "probe.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <numbers>

namespace glintbake::bengine::detail {
namespace {
struct Sample {
    double x, y, r;
};
Sample mix(Sample a, Sample b, double t) {
    return {std::lerp(a.x, b.x, t), std::lerp(a.y, b.y, t), std::lerp(a.r, b.r, t)};
}

// Sparse BC reads keep probe memory independent of the source resolution.
// A reader belongs to one level, including a one-block decoded cache.
struct Reader {
    const Pair& pair;
    unsigned level;
    unsigned w = std::max(1u, pair.normal.width >> level);
    unsigned h = std::max(1u, pair.normal.height >> level);
    std::size_t last = std::size_t(-1);
    be::Block xy{}, mr{};

    Sample at(unsigned x, unsigned y) {
        const auto offset = (std::size_t(y / 4) * ((w + 3) / 4) + x / 4) * 16;
        if (offset != last) {
            auto block = [&](const be::Texture& t) {
                return be::decodeBlock(t.format,
                                       std::span<const std::uint8_t, 16>(&t.levels[level][offset], 16));
            };
            xy = block(pair.normal);
            mr = block(pair.metalRough);
            last = offset;
        }
        const unsigned i = ((y % 4) * 4 + x % 4) * 4;
        return {xy[i] / 127.5 - 1, xy[i + 1] / 127.5 - 1, mr[i + 1] / 255.};
    }

    Sample linear(double u, double v) {
        const double x = std::clamp(u * w - .5, 0., w - 1.);
        const double y = std::clamp(v * h - .5, 0., h - 1.);
        const auto x0 = unsigned(x), y0 = unsigned(y);
        const auto x1 = std::min(w - 1, x0 + 1), y1 = std::min(h - 1, y0 + 1);
        const auto a = mix(at(x0, y0), at(x1, y0), x - x0);
        const auto b = mix(at(x0, y1), at(x1, y1), x - x0);
        return mix(a, b, y - y0);
    }
};

struct Direction {
    double x, y, z;
    Direction(double polar, double azimuth) {
        constexpr double rad = std::numbers::pi / 180;
        x = std::sin(polar * rad) * std::cos(azimuth * rad);
        y = std::sin(polar * rad) * std::sin(azimuth * rad);
        z = std::cos(polar * rad);
    }
};

struct Probe {
    Direction view, light, half;
    Probe(double v, double l, double bearing)
        : view(v, bearing), light(l, bearing), half((v + l) / 2, bearing) {}
};
const std::array<Probe, 8> probes{{{0, 5, 0},
                                   {0, 5, 90},
                                   {0, 15, 0},
                                   {0, 15, 90},
                                   {0, 35, 0},
                                   {0, 35, 90},
                                   {45, -25, 45},
                                   {45, -25, 135}}};
using Responses = std::array<double, probes.size()>;

// Model.slang, direct specular only, unit Fresnel. Reconstruct Z after sampling.
Responses shade(Sample s) {
    const double z = std::sqrt(std::max(0., 1 - s.x * s.x - s.y * s.y));
    const double inv = 1 / std::sqrt(s.x * s.x + s.y * s.y + z * z);
    const auto dot = [&](Direction d) {
        return std::clamp((s.x * d.x + s.y * d.y + z * d.z) * inv, 0., 1.);
    };
    const auto r = std::max(.075, s.r);
    const auto a2 = r * r * r * r;
    Responses result;
    for (std::size_t i = 0; i < probes.size(); ++i) {
        const auto& p = probes[i];
        const double nv = std::max(.001, dot(p.view)), nl = dot(p.light), nh = dot(p.half);
        const double d = 1 + nh * nh * (a2 - 1);
        const double masking =
            nl * std::sqrt(nv * nv * (1 - a2) + a2) + nv * std::sqrt(nl * nl * (1 - a2) + a2);
        result[i] = .5 * nl * a2 / (std::max(1e-5, masking) * std::max(1e-6, d * d));
    }
    return result;
}

Responses reference(Reader& base, unsigned x, unsigned y, unsigned size) {
    Responses sum{};
    for (unsigned j = 0; j < size; ++j)
        for (unsigned i = 0; i < size; ++i) {
            const auto value = shade(base.at(x + i, y + j));
            for (std::size_t k = 0; k < sum.size(); ++k)
                sum[k] += value[k];
        }
    for (auto& v : sum)
        v = std::log1p(v / (size * size));
    return sum;
}

struct Error {
    Responses light{}, delta{};
    void add(const Responses& ref0, const Responses& ref1, const Responses& a, const Responses& b) {
        for (std::size_t i = 0; i < a.size(); ++i) {
            const double e0 = std::log1p(a[i]) - ref0[i], e1 = std::log1p(b[i]) - ref1[i];
            light[i] += .5 * (e0 * e0 + e1 * e1);
            delta[i] += (e1 - e0) * (e1 - e0);
        }
    }
    double score(const Error& baseline, unsigned count) const {
        double loss = 0;
        for (std::size_t i = 0; i < light.size(); ++i) {
            const double a = std::sqrt(light[i] / count), b = std::sqrt(delta[i] / count);
            if (a > 1.03 * std::sqrt(baseline.light[i] / count) + .00025 ||
                b > 1.03 * std::sqrt(baseline.delta[i] / count) + .00025)
                return std::numeric_limits<double>::infinity();
            loss += a + b;
        }
        return loss;
    }
};

// Halton points avoid repeatedly landing on the same phase of a tiled pattern.
double radicalInverse(unsigned n, unsigned base) {
    double result = 0, step = 1;
    for (; n; n /= base) {
        step /= base;
        result += step * (n % base);
    }
    return result;
}
} // namespace

Choice choose(const Pair& stock, const Pair& vmf, const Pair& fit) {
    Reader base{stock, 0};
    const std::array<const Pair*, 3> candidates{&stock, &vmf, &fit};
    std::array<Error, 3> errors{};
    unsigned count = 0;
    for (unsigned size : {3u, 6u, 12u}) {
        if (std::min(base.w, base.h) < 4 * size)
            break;
        const double lod = std::log2(size);
        const auto level = unsigned(lod);
        for (unsigned i = 1; i <= 512; ++i) {
            const auto x = size + unsigned(radicalInverse(i, 2) * (base.w - 3 * size));
            const auto y = size + unsigned(radicalInverse(i, 3) * (base.h - 3 * size));
            const auto dx = i % 2 ? size / 3 : 0, dy = i % 2 ? 0 : size / 3;
            auto a = reference(base, x, y, size), b = reference(base, x + dx, y + dy, size);
            for (std::size_t j = 0; j < candidates.size(); ++j) {
                Reader lo{*candidates[j], level}, hi{*candidates[j], level + 1};
                const auto sample = [&](unsigned sx, unsigned sy) {
                    const double u = (sx + .5 * size) / base.w, v = (sy + .5 * size) / base.h;
                    return shade(mix(lo.linear(u, v), hi.linear(u, v), lod - level));
                };
                errors[j].add(a, b, sample(x, y), sample(x + dx, y + dy));
            }
            ++count;
        }
    }
    if (!count)
        return Choice::stock;
    const auto baseline = errors[0].score(errors[0], count);
    const auto variance = errors[1].score(errors[0], count);
    const auto fitted = errors[2].score(errors[0], count);
    if (std::min(variance, fitted) >= .99 * baseline)
        return Choice::stock;
    return variance <= fitted ? Choice::vmf : Choice::fit;
}
} // namespace glintbake::bengine::detail
