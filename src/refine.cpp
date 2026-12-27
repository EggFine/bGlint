#include "sampling.hpp"
#include <functional>

namespace glintbake::detail {
namespace {
// The radiance is piecewise constant on the base texels. Its integral
// between arbitrary fractional endpoints is bilinear on each cell.
struct Integral {
    std::size_t stride;
    std::vector<double> prefix;
    explicit Integral(Grid g) : stride(std::size_t(g.w) + 1), prefix(stride * (std::size_t(g.h) + 1)) {}
    void build(const Packed& chain, const Light& light) {
        const auto g = chain.levels.front();
        for (std::size_t y = 0; y < g.h; ++y) {
            double sum = 0;
            auto i = y * stride + 1;
            for (std::size_t x = 0; x < g.w; ++x, ++i) {
                sum += light.response(chain.pixels[y * g.w + x]);
                prefix[i + stride] = sum + prefix[i];
            }
        }
    }
    double at(double x, double y) const {
        const auto ix = std::min(std::size_t(x), stride - 2);
        const auto iy = std::min(std::size_t(y), prefix.size() / stride - 2);
        const double a = x - ix, b = y - iy;
        auto i = iy * stride + ix;
        return (1 - b) * ((1 - a) * prefix[i] + a * prefix[i + 1]) +
               b * ((1 - a) * prefix[i + stride] + a * prefix[i + stride + 1]);
    }
    double operator()(double x0, double y0, double x1, double y1) const {
        return std::max(0., (at(x1, y1) - at(x0, y1)) - (at(x1, y0) - at(x0, y0)));
    }
};

} // namespace

// Differentiate the actual log(1 + GGX) response, including correlated masking.
// The frozen normal comes from trilinear filtering the packed RGB codes.
Step correction(const Sample& s, const Light& ray, double target) {
    Vec n = s.normalRGB();
    double nl = ray.l.dot(n), nv = ray.v.dot(n), nh = std::min(1., ray.h.dot(n));
    if (nl <= 0 || nv <= 0 || nh <= 0)
        return {};
    // Use the right derivative at the perceptual roughness floor.
    const double r = std::max(.075, s.alpha / 255.), a = alpha2(r);
    const double gv = std::sqrt(nv * nv * (1 - a) + a), gl = std::sqrt(nl * nl * (1 - a) + a);
    const double g = nl * gv + nv * gl;
    const double denom = 1 + nh * nh * (a - 1);
    const double value = .5 * nl * a / (std::numbers::pi * denom * denom * g);
    const double dg = .5 * (nl * (1 - nv * nv) / gv + nv * (1 - nl * nl) / gl);
    const double slope = 4 / r * (1 - 2 * a * nh * nh / denom - a * dg / g) * value / (1 + value);
    return {slope * (std::log1p(target) - std::log1p(value)), slope * slope};
}

namespace {
constexpr unsigned groups = 4;
constexpr unsigned count = 24;
void accumulate(const Packed& chain, unsigned group, Integral& integral, std::vector<Step>& steps) {
    const auto base = chain.levels.front();
    for (unsigned j = group; j < count; j += groups) {
        constexpr double tilts[]{2., 5., 11., 20.};
        const auto view = j >= 16 ? 44. : 0.;
        const Light ray(view, 2 * tilts[j % 4] - view, 137.50776405 * j);
        integral.build(chain, ray);
        const double dx = fraction(.5 + (j + 1) * .7548776662466927);
        const double dy = fraction(.5 + (j + 1) * .5698402909980532);
        const double f = .25 + .75 * fraction((j + 1) * .6180339887498949);
        for (std::size_t l = 1; l < chain.levels.size(); ++l) {
            const auto fine = chain.levels[l - 1], coarse = chain.levels[l];
            const double width = std::exp2(l - 1 + f);
            for (unsigned y = 0; y < coarse.h; ++y)
                for (unsigned x = 0; x < coarse.w; ++x) {
                    const double u = (x + dx) / coarse.w, v = (y + dy) / coarse.h;
                    const Filter filter(fine, coarse, f, u, v);
                    const double target = average(base, u, v, width, std::cref(integral));
                    const auto step = correction(sample(chain, filter), ray, target);
                    // Diagonal majorizer: weighted squared residual <= weighted
                    // sum of squares since the 8 interpolation weights sum to 1.
                    for (auto t : filter.taps) {
                        if (t.index < chain.baseCount)
                            continue;
                        auto& s = steps[t.index - chain.baseCount];
                        s.numerator += t.weight * step.numerator;
                        s.denominator += t.weight * step.denominator;
                    }
                }
        }
    }
}
} // namespace

void refine(const Packed& chain, std::span<Level> tail, unsigned threads) {
    if (tail.empty())
        return;
    unsigned concurrency = 1;
#ifndef GLINTBAKE_SERIAL
    concurrency = std::clamp(threads ? threads : std::thread::hardware_concurrency(), 1u, groups);
#else
    (void)threads;
#endif
    // Serial builds (including WebAssembly) can reuse one temporary group.
    const unsigned slots = concurrency == 1 ? 2u : groups;
    std::array<std::vector<Step>, groups> accum;
    for (unsigned i = 0; i < slots; ++i)
        accum[i].resize(chain.pixels.size() - chain.baseCount);
    // All temporary allocation precedes worker entry. Always reduce the same
    // four partials in the same order, irrespective of thread count.
    {
        std::vector<Integral> scratch;
        for (unsigned i = 0; i < concurrency; ++i)
            scratch.emplace_back(chain.levels.front());
        auto run = [&](unsigned i) {
            for (unsigned j = i; j < groups; j += concurrency) {
                if (j < slots)
                    accumulate(chain, j, scratch[i], accum[j]);
                else {
                    for (std::size_t k = 0; k < accum[0].size(); ++k)
                        accum[0][k].add(accum[1][k]);
                    std::fill(accum[1].begin(), accum[1].end(), Step{});
                    accumulate(chain, j, scratch[i], accum[1]);
                }
            }
        };
#ifndef GLINTBAKE_SERIAL
        std::vector<std::jthread> pool;
        for (unsigned i = 1; i < concurrency; ++i)
            pool.emplace_back(run, i);
#endif
        run(0);
    }
    std::size_t index = 0;
    for (auto& level : tail)
        for (auto& p : level.pixels) {
            Step sum = accum[0][index];
            for (unsigned i = 1; i < slots; ++i)
                sum.add(accum[i][index]);
            const auto code = chain.pixels[chain.baseCount + index++][3];
            const double r = code / 255.;
            const double limit = std::min(.06, .18 * r);
            const double dr = std::clamp(sum.numerator / (sum.denominator + 2.), -limit, limit);
            const auto adjusted = std::clamp(std::lround((r + dr) * 255), 0l, 255l);
            if (adjusted != code)
                p.roughness = float(adjusted / 255.);
        }
}
} // namespace glintbake::detail
