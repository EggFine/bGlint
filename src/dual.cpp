#include "sampling.hpp"

namespace glintbake {

PackedPair packDual(const DualTexel& t) {
    const auto byte = [](float v) {
        return static_cast<std::uint8_t>(std::lround(255.f * std::clamp(v, 0.f, 1.f)));
    };
    const auto layer = [&](Texel p, std::uint8_t a) -> PackedPair::value_type {
        return {byte(.5f + .5f * p.x), byte(.5f + .5f * p.y), byte(p.roughness), a};
    };
    const auto weight = byte(t.weight);
    return {layer(t.first, weight), layer(t.second, std::uint8_t(255 - weight))};
}

namespace {
using namespace detail;

// Measure separation in unit normal and perceptual roughness coordinates.
// In particular, a gloss discontinuity can split even with constant normals.
struct Feature {
    Vec n{};
    double r = 0;
    Feature operator+(Feature b) const { return {n + b.n, r + b.r}; }
    Feature operator-(Feature b) const { return {n + b.n * (-1), r - b.r}; }
    Feature operator*(double w) const { return {n * w, r * w}; }
    double dot(Feature b) const { return n.dot(b.n) + r * b.r; }
};
Feature feature(Texel t) {
    return {normal(t), t.roughness};
}

struct Stats {
    Feature sum{};
    double mass = 0, minR = 1, maxR = 0;
    void add(Texel p, double w) {
        sum = sum + feature(p) * w;
        mass += w;
        minR = std::min(minR, double(p.roughness));
        maxR = std::max(maxR, double(p.roughness));
    }
    Feature center() const { return sum * (1 / mass); }
    Vec direction() const {
        const double len = sum.n.length();
        return len > 1e-12 * mass ? sum.n * (1 / len) : Vec{0, 0, 1};
    }
    bool uniform() const { return minR == maxR && sum.n.length() >= (1 - 1e-7) * mass; }
};

// The nearest-centroid test is a plane. Revisit the source footprint using
// this plane instead of storing one classification per source texel.
struct Plane {
    Feature axis;
    double threshold;
    Plane(Feature a, Feature b) : axis(b - a), threshold(.5 * (a + b).dot(axis)) {}
    bool side(Texel t) const { return feature(t).dot(axis) > threshold; }
};
struct Group {
    const Footprint& region;
    const Plane& plane;
    bool second;
    const Stats& stats;
    double area() const { return stats.mass; }
    template <class F> void visit(F f) const {
        region.visit([&](Texel t, double w) {
            if (plane.side(t) == second)
                f(t, w);
        });
    }
    Texel lobe() const {
        const auto n = stats.direction();
        return texel(n, stats.uniform() ? stats.minR : fit(*this, n));
    }
};

Feature farthest(const Footprint& region, Feature center) {
    Feature result{};
    double best = -1;
    region.visit([&](Texel p, double) {
        const Feature delta = feature(p) - center;
        const double d = delta.dot(delta);
        if (d > best) {
            best = d;
            result = feature(p);
        }
    });
    return result;
}

struct Decoded {
    Vec n;
    double a2, weight;
    explicit Decoded(PackedPair::value_type bytes) {
        const double x = bytes[0] / 127.5 - 1, y = bytes[1] / 127.5 - 1;
        n = {x, y, std::sqrt(std::max(0., 1 - x * x - y * y))};
        n = n * (1 / n.length());
        a2 = alpha2(bytes[2] / 255.);
        weight = bytes[3] / 255.;
    }
    double evaluate(Vec v, Vec l, Vec h) const {
        return weight * View{n.dot(v), a2}.response(n.dot(l), n.dot(h));
    }
};

// Score both representations against the same 41 linear-light integrals.
// The fixed view is the whole footprint's mean normal, never a cluster axis.
double error(const DualTexel& value, Vec v, const Samples& target) {
    const auto bytes = packDual(value);
    const Decoded a(bytes[0]), b(bytes[1]);
    const auto [t, u] = Basis(v);
    constexpr double k = std::numbers::sqrt2 / 2;
    const std::array<Vec, azimuths> around{t,        (t + u) * k,    u,        (u + t * (-1)) * k,
                                           t * (-1), (t + u) * (-k), u * (-1), (t + u * (-1)) * k};
    double sum = 0;
    for (unsigned i = 0; i < angles.size(); ++i) {
        const auto [c, s] = grid().rings[i];
        const auto count = i ? azimuths : 1u;
        double ring = 0;
        for (unsigned j = 0; j < count; ++j) {
            const Vec h = v * c + around[j] * s;
            const Vec l = h * (2 * c) + v * (-1);
            const double radiance = a.evaluate(v, l, h) + b.evaluate(v, l, h);
            ring += square(std::log1p(radiance) - target[i][j]);
        }
        sum += ring / count;
    }
    return std::sqrt(sum / angles.size());
}

DualTexel split(const Footprint& region, DualOptions options, Texel* fitOutput) {
    Stats all;
    region.visit([&](Texel p, double w) { all.add(p, w); });
    const Vec n = all.direction();
    Samples target;
    const auto fitted = fit(region, n, &target);
    const auto single = texel(n, all.uniform() ? all.minR : fitted);
    if (fitOutput)
        *fitOutput = single;
    DualTexel merged{single, single};
    merged.storedError = merged.singleError = float(error(merged, n, target));
    if (all.uniform() || merged.singleError <= options.minErrorDrop || options.minImprovement >= 1)
        return merged;

    auto a = farthest(region, all.center());
    auto b = farthest(region, a);
    Plane plane(a, b);
    std::array<Stats, 2> stats{};
    for (int step = 0; step < 5; ++step) {
        plane = Plane(a, b);
        stats = {};
        region.visit([&](Texel p, double w) { stats[plane.side(p)].add(p, w); });
        if (stats[0].mass == 0 || stats[1].mass == 0)
            return merged;
        const auto da = stats[0].center() - a, db = stats[1].center() - b;
        if (da.dot(da) + db.dot(db) < 1e-16)
            break;
        a = stats[0].center();
        b = stats[1].center();
    }
    // Fix the weight to its stored code before swapping labels. Rounding a
    // complementary half weight independently would give two 128 codes.
    const auto code = std::lround(255 * stats[0].mass / all.mass);
    if (code == 0 || code == 255)
        return merged;
    DualTexel pair{Group{region, plane, false, stats[0]}.lobe(),
                   Group{region, plane, true, stats[1]}.lobe(), float(code) / 255.f,
                   merged.singleError};
    pair.storedError = float(error(pair, n, target));
    // A relative test alone splits even surfaces whose absolute score is
    // dominated by RGBA8 quantization. Such pairs can hurt interpolation.
    if (pair.storedError >= (1 - options.minImprovement) * merged.singleError ||
        merged.singleError - pair.storedError < options.minErrorDrop)
        return merged;
    return pair;
}

Feature separation(const DualTexel& p) {
    return feature(p.first) - feature(p.second);
}

// Exchanging lobes leaves point samples unchanged, but exchanging only one
// end of a bilinear interpolation can erase both peaks. Propagate a common
// label from coarse to fine, then relax the four-neighbour assignment.
void align(DualLevel& level, const DualLevel* parent) {
    auto& pixels = level.pixels;
    const auto w = level.width, h = level.height;
    for (int sweep = 0; sweep < 3; ++sweep) {
        for (std::size_t i = 0; i < pixels.size(); ++i) {
            const auto k = sweep == 1 ? pixels.size() - 1 - i : i;
            auto& p = pixels[k];
            if (!p.split())
                continue;
            const auto x = k % w, y = k / w;
            Feature guide{};
            if (parent) {
                const auto sx = (2 * x + 1) * parent->width / (2ull * w);
                const auto sy = (2 * y + 1) * parent->height / (2ull * h);
                guide = separation(parent->pixels[sy * parent->width + sx]) * 2;
            }
            if (x)
                guide = guide + separation(pixels[k - 1]);
            if (y)
                guide = guide + separation(pixels[k - w]);
            if (sweep && x + 1 < w)
                guide = guide + separation(pixels[k + 1]);
            if (sweep && y + 1 < h)
                guide = guide + separation(pixels[k + w]);
            const Feature delta = separation(p);
            const double cost = delta.dot(guide);
            if (cost < 0 || (cost == 0 && delta.dot({{1, .5, .25}, .125}) < 0)) {
                std::swap(p.first, p.second);
                p.weight = 1 - p.weight;
            }
        }
    }
}
} // namespace

DualChain detail::dualWithFit(std::span<const Texel> input, unsigned w, unsigned h, DualOptions options,
                              std::vector<Level>* fitOutput) {
    if (!(options.minImprovement >= 0 && options.minImprovement <= 1))
        throw std::invalid_argument("Expected minImprovement in [0,1]");
    if (!(options.minErrorDrop >= 0 && std::isfinite(options.minErrorDrop)))
        throw std::invalid_argument("Expected a finite nonnegative minErrorDrop");
    DualChain chain{detail::normalized(input, w, h), {}};
    while (w > 1 || h > 1) {
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
        chain.mips.emplace_back(w, h, std::vector<DualTexel>(std::size_t(w) * h));
        if (fitOutput)
            fitOutput->emplace_back(w, h, std::vector<Texel>(std::size_t(w) * h));
    }
    detail::reduce(chain.base, std::span(chain.mips), options.threads,
                   [options, fitOutput](const detail::Footprint& f, std::size_t level, std::size_t i) {
                       return split(f, options, fitOutput ? &(*fitOutput)[level].pixels[i] : nullptr);
                   });
    const DualLevel* parent = nullptr;
    for (auto i = chain.mips.rbegin(); i != chain.mips.rend(); ++i) {
        align(*i, parent);
        parent = &*i;
    }
    return chain;
}
DualChain bakeDual(std::span<const Texel> input, std::uint32_t w, std::uint32_t h,
                   DualOptions options) {
    return detail::dualWithFit(input, w, h, options, nullptr);
}
} // namespace glintbake
