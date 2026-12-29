#include "sweep_trial.hpp"
#include <functional>
#include <optional>
#include <type_traits>
#ifndef BGLINT_SERIAL
#include <barrier>
#include <latch>
#endif

namespace bglint::detail {
namespace {
// The radiance is piecewise constant on the base texels. Its integral
// between arbitrary fractional endpoints is bilinear on each cell.
struct Integral {
    std::size_t stride;
    std::vector<double> prefix;
    explicit Integral(Grid g) : stride(std::size_t(g.w) + 1), prefix(stride * (std::size_t(g.h) + 1)) {}
    // Two separable scans. The summation order is independent of worker count.
    template <class Sync>
    void build(const Packed& chain, const Light& light, unsigned id, unsigned workers, Sync sync) {
        const auto g = chain.levels.front();
        for (std::size_t y = id; y < g.h; y += workers) {
            double sum = 0;
            auto i = (y + 1) * stride + 1;
            for (std::size_t x = 0; x < g.w; ++x) {
                sum += light.response(chain.pixels[y * g.w + x]);
                prefix[i + x] = sum;
            }
        }
        sync();
        // Traverse small strips of adjacent columns for cache locality.
        constexpr std::size_t strip = 128;
        for (std::size_t x = 1 + id * strip; x < stride; x += strip * workers) {
            const auto width = std::min(strip, stride - x);
            for (std::size_t y = 1; y < g.h; ++y) {
                auto row = prefix.data() + y * stride + x;
                for (std::size_t i = 0; i < width; ++i)
                    row[stride + i] += row[i];
            }
        }
        sync();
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
Gradient gradient(const Sample& s, const Light& ray, double target) {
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
    // ∂log(1+L) / ∂(n.v, n.l, n.h). Cancel the apparent singularity at nl=0.
    const double cd = .5 * a / (std::numbers::pi * denom * denom * g);
    const double lv = -value * (nl * (1 - a) * nv / gv + gl) / g;
    const double ll = cd * nv * a / (g * gl);
    const double lh = value * 4 * nh * (1 - a) / denom;
    const Vec d = ray.v * lv + ray.l * ll + ray.h * lh;
    // Pull back through normalization of the interpolated UNORM sample.
    const Vec m = s.rgb * (1 / 127.5) + Vec{-1, -1, -1};
    const Vec jac = (d + n * (-n.dot(d))) * (1 / (std::max(1e-8, m.length()) * (1 + value)));
    return {jac, slope, std::log1p(target) - std::log1p(value)};
}

namespace {
struct Block {
    // A symmetric 3x3 normal equation in local tangent, bitangent, roughness.
    Step r;
    float xx{}, xy{}, yy{}, xr{}, yr{}, x{}, y{};
    void add(const Gradient& g, const Texel& p, double w) {
        const Basis frame(normal(p));
        const double a = g.normal.dot(frame.tangent), b = g.normal.dot(frame.bitangent);
        xx += w * a * a;
        xy += w * a * b;
        yy += w * b * b;
        xr += w * a * g.roughness;
        yr += w * b * g.roughness;
        x += w * a * g.residual;
        y += w * b * g.residual;
        r.numerator += w * (g.roughness * g.residual);
        r.denominator += w * square(g.roughness);
    }
};

double radius(double r) {
    return std::min(.06, .18 * r);
}

void roughen(Texel& p, RGBA8 code, Step step) {
    const double r = code[3] / 255.;
    const double limit = radius(r);
    const double dr = std::clamp(step.numerator / (step.denominator + 2.), -limit, limit);
    const auto adjusted = std::clamp(std::lround((r + dr) * 255), 0l, 255l);
    if (adjusted != code[3])
        p.roughness = float(adjusted / 255.);
}

// Schur complement of roughness gives a 2x2 system for the tangent
// displacement. For each actual RGB code, re-solve the scalar problem
// including the off-diagonal terms and compare the quantized objectives.
void optimize(Texel& p, RGBA8 code, const Block& b) {
    const double r = code[3] / 255., rr = b.r.denominator + 2.;
    const double xx = b.xx + 12., yy = b.yy + 12.;
    const double a = xx - b.xr * b.xr / rr, c = yy - b.yr * b.yr / rr, d = b.xy - b.xr * b.yr / rr;
    const double u = b.x - b.xr * b.r.numerator / rr, v = b.y - b.yr * b.r.numerator / rr;
    const double det = a * c - d * d;
    if (!(det > 0)) {
        roughen(p, code, b.r);
        return;
    }
    const double dx = (c * u - d * v) / det, dy = (a * v - d * u) / det;
    // An angular change has a larger effect on a narrow lobe.
    const double limit = std::min(.045, .25 * r * r);
    const double scale = limit / std::max(1e-12, std::max(limit, std::sqrt(dx * dx + dy * dy)));
    const Basis frame(normal(p));
    Vec orig = Vec{double(code[0]), double(code[1]), double(code[2])} * (1 / 127.5) + Vec{-1, -1, -1};
    double best = 0.;
    Texel output = p;
    auto consider = [&](Texel q) {
        const auto rgb = packSingle(q);
        const Vec delta{(int(rgb[0]) - code[0]) / 127.5, (int(rgb[1]) - code[1]) / 127.5,
                        (int(rgb[2]) - code[2]) / 127.5};
        constexpr double cosLimit = 0.9986295347545738; // 3 degrees, after packing
        const auto moved = orig + delta;
        if (orig.dot(moved) < cosLimit * orig.length() * moved.length() ||
            normal(p).dot(normal(q)) < cosLimit)
            return;
        const double x = frame.tangent.dot(delta), y = frame.bitangent.dot(delta);
        const double g = b.r.numerator - b.xr * x - b.yr * y;
        const double dr = std::clamp(g / rr, -radius(r), radius(r));
        const auto adjusted = std::clamp(std::lround((r + dr) * 255), 0l, 255l);
        const double z = (adjusted - code[3]) / 255.;
        const double value = xx * x * x + yy * y * y + 2 * b.xy * x * y - 2 * (b.x * x + b.y * y) +
                             rr * z * z - 2 * g * z;
        if (value < best) {
            best = value;
            output = q;
            if (adjusted != code[3])
                output.roughness = float(adjusted / 255.);
        }
    };
    consider(p);
    Vec n = orig + frame.tangent * (scale * dx) + frame.bitangent * (scale * dy);
    n.z = std::max(n.z, 0.);
    if (scale * std::sqrt(dx * dx + dy * dy) > 1e-6)
        consider(texel(n * (1 / n.length()), p.roughness));
    p = output;
}

// The workers share integral storage and a single set of equations. Never
// start a partial team if a thread could not be created.
template <class F> void parallel(unsigned threads, F task) {
#ifndef BGLINT_SERIAL
    const unsigned workers =
        std::clamp(threads ? threads : std::thread::hardware_concurrency(), 1u, 4u);
    if (workers > 1) {
        std::barrier gate(workers);
        std::latch ready(1);
        bool abort = false;
        const auto sync = [&] { gate.arrive_and_wait(); };
        std::vector<std::jthread> pool;
        try {
            for (unsigned i = 1; i < workers; ++i)
                pool.emplace_back([&, i] {
                    ready.wait();
                    if (!abort)
                        task(i, workers, sync);
                });
        } catch (...) {
            abort = true;
            ready.count_down();
            throw;
        }
        ready.count_down();
        task(0, workers, sync);
        return;
    }
#else
    (void)threads;
#endif
    task(0, 1, [] {});
}

// Alternating row bands have no shared taps, including across the repeat
// seam. Separating odd and even LODs also prevents writes to a common level.
// Fixed bands keep the per-texel accumulation order identical in WASM.
template <class F>
void bands(const Packed& chain, unsigned phase, unsigned id, unsigned workers, F job) {
    for (std::size_t l = 1 + phase / 2; l < chain.levels.size(); l += 2) {
        const auto h = chain.levels[l].h;
        const unsigned pairs = std::min(4u, h / 2);
        if (!pairs) {
            if (id == 0 && phase % 2 == 0)
                job(l, 0, h);
            continue;
        }
        for (unsigned i = id; i < pairs; i += workers) {
            const auto edge = [&](unsigned k) { return unsigned(std::uint64_t(h) * k / (2 * pairs)); };
            const auto k = 2 * i + phase % 2;
            job(l, edge(k), edge(k + 1));
        }
    }
}

template <bool jointMode, bool sweep = false>
void solve(const Packed& chain, std::span<Level> tail, unsigned threads, std::span<Level> joint) {
    const auto base = chain.levels.front();
    Integral integral(base);
    std::optional<Integral> adjacent;
    if constexpr (sweep)
        adjacent.emplace(base);
    using Equation = std::conditional_t<jointMode, Block, Step>;
    std::vector<Equation> blocks(chain.pixels.size() - chain.baseCount);
    parallel(chain.baseCount >= 4096 ? threads : 1, [&](unsigned id, unsigned workers, auto sync) {
        for (unsigned j = 0; j < 24; ++j) {
            constexpr double tilts[]{2., 5., 11., 20.};
            const auto view = j >= 16 ? 44. : 0.;
            const Light ray(view, 2 * tilts[j % 4] - view, 137.50776405 * j);
            integral.build(chain, ray, id, workers, sync);
            Light next = ray;
            if constexpr (sweep) {
                if (j >= 16) {
                    next = trial::adjacent(ray);
                    adjacent->build(chain, next, id, workers, sync);
                }
            }
            const double dx = fraction(.5 + (j + 1) * .7548776662466927);
            const double dy = fraction(.5 + (j + 1) * .5698402909980532);
            const double f = .25 + .75 * fraction((j + 1) * .6180339887498949);
            for (unsigned phase = 0; phase < 4; ++phase) {
                bands(chain, phase, id, workers, [&](std::size_t l, unsigned first, unsigned end) {
                    const auto fine = chain.levels[l - 1], coarse = chain.levels[l];
                    const double width = std::exp2(l - 1 + f);
                    for (unsigned y = first; y < end; ++y)
                        for (unsigned x = 0; x < coarse.w; ++x) {
                            const double u = (x + dx) / coarse.w, v = (y + dy) / coarse.h;
                            const Filter filter(fine, coarse, f, u, v);
                            const double target = average(base, u, v, width, std::cref(integral));
                            const auto s = sample(chain, filter);
                            const auto g = gradient(s, ray, target);
                            Gradient angular;
                            if constexpr (sweep) {
                                if (j >= 16) {
                                    const double second =
                                        average(base, u, v, width, std::cref(*adjacent));
                                    angular = trial::difference(s, ray, next, target, second, g);
                                }
                            }
                            for (auto t : filter.taps) {
                                if (t.index < chain.baseCount)
                                    continue;
                                auto& b = blocks[t.index - chain.baseCount];
                                if constexpr (jointMode) {
                                    const auto i = t.index < coarse.offset ? l - 1 : l;
                                    const auto& texel =
                                        joint[i - 1].pixels[t.index - chain.levels[i].offset];
                                    b.add(g, texel, t.weight);
                                    if constexpr (sweep) {
                                        if (j >= 16)
                                            b.add(angular, texel, t.weight);
                                    }
                                } else {
                                    b.numerator += t.weight * (g.roughness * g.residual);
                                    b.denominator += t.weight * square(g.roughness);
                                }
                            }
                        }
                });
                sync();
            }
        }
        // No neighboring reads after the last barrier.
        for (std::size_t l = 1; l < chain.levels.size(); ++l) {
            const auto grid = chain.levels[l];
            const auto size = std::size_t(grid.w) * grid.h;
            for (std::size_t i = id; i < size; i += workers) {
                const auto code = chain.pixels[grid.offset + i];
                const auto& eq = blocks[grid.offset + i - chain.baseCount];
                if constexpr (jointMode) {
                    if (!tail.empty())
                        roughen(tail[l - 1].pixels[i], code, eq.r);
                    optimize(joint[l - 1].pixels[i], code, eq);
                } else
                    roughen(tail[l - 1].pixels[i], code, eq);
            }
        }
    });
}
template <bool sweep>
void refineImpl(const Packed& chain, std::span<Level> tail, unsigned threads, std::span<Level> joint) {
    if (chain.levels.size() == 1)
        return;
    if (!joint.empty()) {
        // A constant normal map has no directional detail to recover.
        const auto& first = chain.pixels.front();
        const auto same = [&](const RGBA8& p) {
            return std::equal(p.begin(), p.begin() + 3, first.begin());
        };
        if (!std::all_of(chain.pixels.begin(), chain.pixels.begin() + chain.baseCount, same)) {
            solve<true, sweep>(chain, tail, threads, joint);
            return;
        }
        solve<false>(chain, joint, threads, {});
        if (!tail.empty())
            std::copy(joint.begin(), joint.end(), tail.begin());
    } else
        solve<false>(chain, tail, threads, {});
}
} // namespace

void refine(const Packed& chain, std::span<Level> tail, unsigned threads, std::span<Level> joint) {
    refineImpl<false>(chain, tail, threads, joint);
}

#ifdef BGLINT_SWEEP_TRIAL
void trial::apply(const Packed& chain, std::span<Level> tail, unsigned threads, bool enabled) {
    if (enabled)
        refineImpl<true>(chain, {}, threads, tail);
    else
        refineImpl<false>(chain, {}, threads, tail);
}
#endif
} // namespace bglint::detail
