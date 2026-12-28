#pragma once
#include "internal.hpp"
#include <glintbake/dual.hpp>

namespace glintbake::detail {
// Positions use normalized UVs. Filter the UNORM codes first,
// then normalize, exactly as in the texture sampling contract.
struct Grid {
    unsigned w, h;
    std::size_t offset;
};

struct Packed {
    std::vector<RGBA8> pixels;
    std::vector<Grid> levels;
    std::size_t baseCount;
    Packed(const Level& base, std::span<const Level> tail) : baseCount(base.pixels.size()) {
        auto count = baseCount;
        for (const auto& level : tail)
            count += level.pixels.size();
        pixels.reserve(count);
        auto append = [&](const Level& level) {
            levels.push_back({level.width, level.height, pixels.size()});
            for (auto p : level.pixels)
                pixels.push_back(packSingle(p));
        };
        append(base);
        for (const auto& level : tail)
            append(level);
    }
};

struct Tap {
    std::size_t index;
    double weight;
};

struct Filter {
    std::array<Tap, 8> taps;
    // Repeat addressing also covers 1D levels, where two taps coincide.
    Filter(const Grid& a, const Grid& b, double f, double u, double v) {
        auto put = [&](Grid g, double scale, unsigned slot) {
            const auto axis = [](double p, unsigned n) {
                double s = p * n - .5;
                double lo = std::floor(s);
                std::size_t first = lo < 0 ? n - 1 : std::size_t(lo);
                if (first >= n)
                    first = 0;
                struct Axis {
                    std::size_t i, j;
                    double t;
                };
                return Axis{first, first + 1 == n ? 0 : first + 1, s - lo};
            };
            auto x = axis(u, g.w), y = axis(v, g.h);
            auto row0 = g.offset + y.i * g.w, row1 = g.offset + y.j * g.w;
            taps[slot] = {row0 + x.i, scale * (1 - y.t) * (1 - x.t)};
            taps[slot + 1] = {row0 + x.j, scale * (1 - y.t) * x.t};
            taps[slot + 2] = {row1 + x.i, scale * y.t * (1 - x.t)};
            taps[slot + 3] = {row1 + x.j, scale * y.t * x.t};
        };
        put(a, 1 - f, 0);
        put(b, f, 4);
    }
};

struct Sample {
    Vec rgb{};
    double alpha = 0;
    void add(RGBA8 pixel, double weight) {
        rgb = rgb + Vec{double(pixel[0]), double(pixel[1]), double(pixel[2])} * weight;
        alpha += pixel[3] * weight;
    }
    Vec normalRGB() const {
        Vec n = rgb * (1 / 127.5) + Vec{-1, -1, -1};
        const double len = n.length();
        return len > 1e-12 ? n * (1 / len) : Vec{0, 0, 1};
    }
    Vec normalXY() const {
        const double x = rgb.x / 127.5 - 1, y = rgb.y / 127.5 - 1;
        const double d = x * x + y * y;
        if (d > 1)
            return Vec{x, y, 0} * (1 / std::sqrt(d));
        return {x, y, std::sqrt(1 - d)};
    }
};
inline Sample sample(const Packed& chain, const Filter& filter) {
    Sample s;
    for (auto tap : filter.taps)
        s.add(chain.pixels[tap.index], tap.weight);
    return s;
}
struct Light {
    Vec v, l, h;
    // View and light are coplanar with the tangent-space Z axis.
    Light(double view, double light, double bearing) {
        const double k = std::numbers::pi / 180;
        const Vec t{std::cos(k * bearing), std::sin(k * bearing), 0};
        auto dir = [&](double theta) {
            return t * std::sin(k * theta) + Vec{0, 0, std::cos(k * theta)};
        };
        v = dir(view);
        l = dir(light);
        h = dir(.5 * (view + light));
    }
    double response(Vec n, double roughness) const {
        return View{v.dot(n), alpha2(roughness)}.response(l.dot(n), h.dot(n));
    }
    double response(RGBA8 data) const {
        Sample s;
        s.add(data, 1);
        return response(s.normalRGB(), data[3] / 255.);
    }
};

struct Step {
    double numerator = 0, denominator = 0;
    void add(const Step& other) {
        numerator += other.numerator;
        denominator += other.denominator;
    }
};
struct Gradient {
    Vec normal{};
    double roughness = 0, residual = 0;
};
Gradient gradient(const Sample& s, const Light& ray, double target);
inline Step correction(const Sample& s, const Light& ray, double target) {
    const auto g = gradient(s, ray, target);
    return {g.roughness * g.residual, square(g.roughness)};
}
inline double fraction(double v) {
    return v - std::floor(v);
}

// Integrate one periodic footprint, splitting only at tile boundaries.
// Input center is in [0,1), width in source texels. Clamp each axis of
// the footprint to one period, including at the end of a non-square chain.
template <class F> double average(Grid g, double u, double v, double width, F rect) {
    const double sx = std::min(double(g.w), width), sy = std::min(double(g.h), width);
    const auto span = [](double c, double d, double n, auto f) {
        double lo = c * n - .5 * d;
        if (lo < 0)
            lo += n;
        const double hi = lo + d;
        if (hi <= n)
            return f(lo, hi);
        return f(lo, n) + f(0., hi - n);
    };
    return span(v, sy, g.h,
                [&](double y0, double y1) {
                    return span(u, sx, g.w, [&](double x0, double x1) { return rect(x0, y0, x1, y1); });
                }) /
           (sx * sy);
}
DualChain dualWithFit(std::span<const Texel> input, unsigned width, unsigned height,
                      DualOptions options, std::vector<Level>* fit);
void refine(const Packed& chain, std::span<Level> tail, unsigned threads, std::span<Level> joint = {});
} // namespace glintbake::detail
