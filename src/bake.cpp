#include <glintbake/bake.hpp>

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <thread>

namespace glintbake {
namespace {

struct Vec {
    double x, y, z;
    Vec operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec operator+(Vec v) const { return {x + v.x, y + v.y, z + v.z}; }
    double dot(Vec v) const { return x * v.x + y * v.y + z * v.z; }
    double length() const { return std::sqrt(dot(*this)); }
};

Vec normal(Texel t) {
    return {t.x, t.y, t.z};
}
Texel texel(Vec v, double r) {
    return {float(v.x), float(v.y), float(v.z), float(r)};
}
double square(double x) {
    return x * x;
}
double alpha2(double r) {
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

double fit(const Footprint& region, Vec n) {
    static const Quadrature q;
    // Orthonormal tangent basis for the upper hemisphere.
    const double d = 1 / (1 + n.z);
    const Vec tangent{1 - n.x * n.x * d, -n.x * n.y * d, -n.x};
    const Vec bitangent{tangent.y, 1 - n.y * n.y * d, -n.y};
    std::array<std::array<double, azimuths>, angles.size()> radiance{};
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
        for (unsigned j = 0; j < count; ++j)
            target[i] += std::log1p(radiance[i][j] / region.area()) / count;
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

// Every footprint reads the same immutable source. Start the most expensive
// texels first so the last 1x1 reduction can run alongside the finer levels.
// Ranges describe whole levels. No per-pixel queue or partial sums are needed.
struct WorkRange {
    Level& dst;
    std::size_t begin, end, batch;
};

void reduce(std::span<Level> levels, Options options) {
    const Level& src = levels.front();
    std::vector<WorkRange> jobs;
    std::size_t total = 0;
    for (std::size_t i = levels.size() - 1; i > 0; --i) {
        Level& dst = levels[i];
        const auto size = dst.pixels.size();
        const auto area = src.pixels.size() / size;
        const auto batch = std::clamp<std::size_t>(512 / area, 1, 128);
        const auto count = (size - 1) / batch + 1;
        jobs.push_back({dst, total, total + count, batch});
        total += count;
    }
    const unsigned requested = options.threads ? options.threads : std::thread::hardware_concurrency();
    const std::size_t count = std::min<std::size_t>(std::clamp(requested, 1u, 64u), total);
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
            Level& dst = range->dst;
            const auto first = (id - range->begin) * range->batch;
            const auto end = std::min(first + range->batch, dst.pixels.size());
            for (auto i = first; i < end; ++i) {
                const Interval xs(unsigned(i % dst.width), src.width, dst.width);
                const Interval ys(unsigned(i / dst.width), src.height, dst.height);
                dst.pixels[i] = filter({src, xs, ys}, options.method);
            }
        }
    };
    std::vector<std::jthread> pool;
    if (src.pixels.size() >= 4096)
        for (std::size_t i = 1; i < count; ++i)
            pool.emplace_back(work);
    work();
}

} // namespace

std::vector<Level> bake(std::span<const Texel> input, std::uint32_t w, std::uint32_t h,
                        Options options) {
    if (!w || !h || std::uint64_t(w) * h != input.size())
        throw std::invalid_argument("Image dimensions must match a non-empty pixel buffer");
    if (options.method != Method::box && options.method != Method::vmf && options.method != Method::fit)
        throw std::invalid_argument("Unknown filtering method");
    std::vector<Level> levels;
    levels.reserve(std::bit_width(std::max(w, h)));
    auto& top = levels.emplace_back(w, h, std::vector<Texel>{});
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
    while (w > 1 || h > 1) {
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
        levels.emplace_back(w, h, std::vector<Texel>(std::size_t(w) * h));
    }
    reduce(levels, options);
    return levels;
}

} // namespace glintbake
