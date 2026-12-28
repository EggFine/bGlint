#pragma once
#include <bglint/bake.hpp>

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numbers>
#include <stdexcept>
#ifndef BGLINT_SERIAL
#include <thread>
#endif

namespace bglint::detail {

struct Vec {
    double x, y, z;
    Vec operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec operator+(Vec v) const { return {x + v.x, y + v.y, z + v.z}; }
    double dot(Vec v) const { return x * v.x + y * v.y + z * v.z; }
    double length() const { return std::sqrt(dot(*this)); }
};

inline Vec normal(Texel t) {
    return {t.x, t.y, t.z};
}
inline Texel texel(Vec v, double r) {
    return {float(v.x), float(v.y), float(v.z), float(r)};
}
inline double square(double x) {
    return x * x;
}
inline double alpha2(double r) {
    return square(square(std::max(0.075, r)));
}

// Isotropic GGX with height-correlated Smith visibility, F=1, including N.L.
// nv and alpha are shared by all 41 samples of a source texel.
struct View {
    double nv, a2;
    double projected = std::sqrt(square(nv) * (1 - a2) + a2);

    double response(double nl, double nh) const {
        if (nl <= 0 || nv <= 0 || nh <= 0)
            return 0;
        const double denom = 1 + square(std::min(nh, 1.0)) * (a2 - 1);
        const double masking = nl * projected + nv * std::sqrt(square(nl) * (1 - a2) + a2);
        return 0.5 * nl * a2 / (std::numbers::pi * square(denom) * masking);
    }
};

// Use the exact overlap of each original pixel and the output footprint.
// Rational boundaries keep odd sizes and the last row/column in the average.
struct Interval {
    using Wide = std::uint64_t;
    Wide lo, hi, step;
    Interval(unsigned x, unsigned src, unsigned dst)
        : lo(Wide(x) * src), hi((Wide(x) + 1) * src), step(dst) {}
    Wide begin() const { return lo / step; }
    Wide end() const { return (hi - 1) / step + 1; }
    Wide weight(Wide x) const { return std::min(hi, (x + 1) * step) - std::max(lo, x * step); }
};

struct Footprint {
    const Level& src;
    Interval xs, ys;

    template <class F> void visit(F f) const {
        for (auto y = ys.begin(); y < ys.end(); ++y) {
            const auto wy = ys.weight(y);
            for (auto x = xs.begin(); x < xs.end(); ++x)
                f(src.pixels[y * src.width + x], double(wy * xs.weight(x)));
        }
    }
    double area() const { return double(src.width) * src.height; }
};

// For V aligned with the mean normal, a single GGX lobe is rotationally
// symmetric. Minimize log-response error by comparing just the ring means.
constexpr std::array<double, 6> angles{0, 2, 5, 10, 18, 30}; // half-vector tilt in degrees
constexpr unsigned azimuths = 8;
using Profile = std::array<double, angles.size()>;
struct Ring {
    double cosine, sine;
};

struct Quadrature {
    std::array<Ring, angles.size()> rings;
    std::array<Profile, 256> candidates;
    Quadrature() {
        for (std::size_t i = 0; i < angles.size(); ++i) {
            const double theta = angles[i] * std::numbers::pi / 180;
            rings[i] = {std::cos(theta), std::sin(theta)};
            for (unsigned code = 0; code < candidates.size(); ++code)
                candidates[code][i] = std::log1p(
                    View{1, alpha2(code / 255.0)}.response(std::cos(2 * theta), rings[i].cosine));
        }
    }
};

using Samples = std::array<std::array<double, azimuths>, angles.size()>;
inline const Quadrature& grid() {
    static const Quadrature q;
    return q;
}

struct Basis {
    Vec tangent, bitangent;
    explicit Basis(Vec n) {
        const double d = 1 / (1 + n.z);
        tangent = {1 - n.x * n.x * d, -n.x * n.y * d, -n.x};
        bitangent = {tangent.y, 1 - n.y * n.y * d, -n.y};
    }
};

template <class Region> double fit(const Region& region, Vec n, Samples* probes = nullptr) {
    const auto& q = grid();
    const auto [tangent, bitangent] = Basis(n);
    Samples radiance{};
    region.visit([&](Texel p, double weight) {
        const Vec m = normal(p);
        const double nv = m.dot(n), x = m.dot(tangent), y = m.dot(bitangent);
        if (nv <= 0)
            return;
        const View view{nv, alpha2(p.roughness)};
        constexpr double k = std::numbers::sqrt2 / 2;
        const double slope[]{x, (x + y) * k, y, (y - x) * k, -x, -(x + y) * k, -y, (x - y) * k};
        radiance[0][0] += weight * view.response(nv, nv);
        for (std::size_t i = 1; i < angles.size(); ++i) {
            const auto [c, s] = q.rings[i];
            for (unsigned j = 0; j < azimuths; ++j) {
                const double nh = nv * c + slope[j] * s;
                const double nl = 2 * c * nh - nv;
                radiance[i][j] += weight * view.response(nl, nh);
            }
        }
    });

    Profile target{};
    for (std::size_t i = 0; i < angles.size(); ++i) {
        const unsigned count = i == 0 ? 1 : azimuths;
        for (unsigned j = 0; j < count; ++j) {
            const double logValue = std::log1p(radiance[i][j] / region.area());
            if (probes)
                (*probes)[i][j] = logValue;
            target[i] += logValue / count;
        }
    }
    double lowest = std::numeric_limits<double>::infinity();
    unsigned best = 0;
    for (unsigned code = 19; code < q.candidates.size(); ++code) {
        double loss = 0;
        for (std::size_t i = 0; i < angles.size(); ++i)
            loss += square(q.candidates[code][i] - target[i]);
        if (loss < lowest) {
            lowest = loss;
            best = code;
        }
    }
    return best / 255.0;
}

template <class Region> Texel filter(const Region& region, Method method) {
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

// Every footprint reads the same immutable source. Start the most expensive
// texels first so the last 1x1 reduction can run alongside the finer levels.
// Ranges describe whole levels. No per-pixel queue or partial sums are needed.
struct WorkRange {
    std::size_t level, begin, end, batch;
};

template <class Output, class Filter>
void reduce(const Level& src, std::span<Output> levels, unsigned threads, Filter filter) {
    std::vector<WorkRange> jobs;
    std::size_t total = 0;
    for (std::size_t i = levels.size(); i-- > 0;) {
        Output& dst = levels[i];
        const auto size = dst.pixels.size();
        const auto area = src.pixels.size() / size;
        const auto batch = std::clamp<std::size_t>(512 / area, 1, 128);
        const auto count = (size - 1) / batch + 1;
        jobs.push_back({i, total, total + count, batch});
        total += count;
    }
    std::atomic<std::size_t> next{0};
    auto work = [&] {
        auto range = jobs.begin();
        for (;;) {
            const auto id = next.fetch_add(1, std::memory_order_relaxed);
            if (id >= total)
                break;
            // Each worker sees strictly increasing indices.
            while (id >= range->end)
                ++range;
            Output& dst = levels[range->level];
            const auto first = (id - range->begin) * range->batch;
            const auto end = std::min(first + range->batch, dst.pixels.size());
            for (auto i = first; i < end; ++i) {
                const Interval xs(unsigned(i % dst.width), src.width, dst.width);
                const Interval ys(unsigned(i / dst.width), src.height, dst.height);
                const auto region = Footprint{src, xs, ys};
                dst.pixels[i] = filter(region, range->level, i);
            }
        }
    };
#ifndef BGLINT_SERIAL
    const unsigned requested = threads ? threads : std::thread::hardware_concurrency();
    const std::size_t count = std::min<std::size_t>(std::clamp(requested, 1u, 64u), total);
    std::vector<std::jthread> pool;
    if (src.pixels.size() >= 4096)
        for (std::size_t i = 1; i < count; ++i)
            pool.emplace_back(work);
#else
    (void)threads;
#endif
    work();
}

void normalizePixels(Level& image);
std::vector<Level> buildMips(const Level& base, Options options);
Level normalized(std::span<const Texel> input, std::uint32_t w, std::uint32_t h);
} // namespace bglint::detail
