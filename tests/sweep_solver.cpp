#include "sweep_trial.hpp"
#include <iostream>
#include <stdexcept>

using namespace bglint;
using namespace bglint::detail;

namespace {
void check(bool ok, const char* msg) {
    if (!ok)
        throw std::runtime_error(msg);
}

void derivatives() {
    std::size_t dark = 0, trials = 0;
    for (unsigned j = 16; j < 24; ++j) {
        constexpr double tilts[]{2., 5., 11., 20.};
        const Light a(44, 2 * tilts[j % 4] - 44, 137.50776405 * j);
        const auto b = trial::adjacent(a);
        check((a.v + b.v * -1.).length() == 0 && std::abs(b.h.length() - 1) < 1e-13, "Wrong angle");
        // Place the sampled normal halfway between the two terminators.
        const Vec xy{a.v.x, a.v.y, 0};
        const Vec horizon{xy.x, xy.y, -.5 * xy.dot(a.l + b.l) / a.l.z};
        for (Vec m : {horizon, Vec{.28, -.09, .81}, Vec{-.004, .02, .98}, Vec{.8, .5, .3},
                      Vec{-.8, -.4, .15}}) {
            for (double rough : {.04, .14, .38, .72, .96}) {
                const Sample s{(m + Vec{1, 1, 1}) * 127.5, rough * 255};
                const auto scalar = [&](Light l, Vec pos, double r) {
                    return std::log1p(l.response(pos * (1. / pos.length()), r));
                };
                const auto value = [&](Vec pos, double r) {
                    return scalar(b, pos, r) - scalar(a, pos, r);
                };
                const auto x = scalar(a, m, rough), y = scalar(b, m, rough);
                dark += (x == 0) != (y == 0);
                const auto g = trial::difference(s, a, b, .12, .19, gradient(s, a, .12));
                check(std::abs(g.residual - (std::log1p(.19) - std::log1p(.12) - (y - x))) < 1e-10,
                      "Wrong residual for shadow or horizon");
                const double ta = std::expm1(x), tb = std::expm1(y);
                check(std::abs(trial::difference(s, a, b, ta, tb, gradient(s, a, ta)).residual) < 1e-10,
                      "Exact target introduced drift");
                for (const auto& d : {Vec{1, 0, 0}, Vec{0, 1, 0}, Vec{0, 0, 1}, Vec{}}) {
                    double dr = d.length() == 0 ? 1. : 0.;
                    const auto diff = [&](double h) {
                        return value(m + d * h, rough + dr * h) - value(m + d * (-h), rough - dr * h);
                    };
                    const double eps = 1e-5;
                    const double numerical = (8 * diff(eps) - diff(2 * eps)) / (12 * eps);
                    const double analytic = g.normal.dot(d) + g.roughness * dr;
                    check(std::abs(analytic - numerical) < 4e-6 * (1 + std::abs(numerical)),
                          "Angular derivative mismatch");
                    ++trials;
                }
            }
        }
    }
    check(dark > 0, "Missing horizon test");
    std::cout << trials << " finite differences, " << dark << " horizon crossings\n";
}

void chain(unsigned w, unsigned h, bool flat) {
    std::vector<Texel> pixels;
    for (unsigned i = 0; i < w * h; ++i)
        pixels.push_back({flat ? 0.f : float(.36 * std::sin(i * .7)),
                          flat ? 0.f : float(.19 * std::cos(i * .37)), 1.f,
                          float((i * 17) % 256) / 255.f});
    auto fit = bake(pixels, w, h, {Method::fit, 1});
    const Packed source(fit.front(), std::span(fit).subspan(1));
    auto solve = [&](bool enabled, unsigned threads) {
        auto output = fit;
        trial::apply(source, std::span(output).subspan(1), threads, enabled);
        return Packed(output.front(), std::span(output).subspan(1));
    };
    auto joint = bake(pixels, w, h, {Method::joint, 1});
    auto zero = solve(false, 1), one = solve(true, 1), many = solve(true, 4);
    check(zero.pixels == Packed(joint.front(), std::span(joint).subspan(1)).pixels,
          "Zero weight changed joint");
    check(one.pixels == many.pixels, "Schedule-dependent trial");
    if (flat)
        check(one.pixels == zero.pixels, "Constant directions changed");
    if (!flat && w * h > 4096)
        check(one.pixels != zero.pixels, "Angular equation was ignored");
    for (std::size_t k = 0; k < one.pixels.size(); ++k) {
        auto p = source.pixels[k], q = one.pixels[k];
        if (k < source.baseCount)
            check(p == q, "Changed level zero");
        Sample x, y;
        x.add(p, 1);
        y.add(q, 1);
        check(x.normalRGB().dot(y.normalRGB()) >= std::cos(std::numbers::pi / 60) - 1e-12,
              "Packed rotation exceeds cap");
        check(std::abs(int(p[3]) - int(q[3])) <= 16, "Roughness trust region");
    }
    for (std::size_t n = 1; n < one.levels.size(); ++n) {
        auto get = [&](double u, double v) {
            const Filter filter(one.levels[n - 1], one.levels[n], .47, u, v);
            return sample(one, filter);
        };
        auto x = get(0., 0.), y = get(1., 1.);
        check((x.rgb + y.rgb * -1.).length() < 1e-10 && std::abs(x.alpha - y.alpha) < 1e-10,
              "Broken repeat seam");
    }
}
} // namespace

int main() {
    derivatives();
    for (auto [w, h] : {std::pair{1u, 1u}, {1u, 19u}, {7u, 1u}, {3u, 5u}, {9u, 13u}, {67u, 73u}})
        for (bool flat : {false, true})
            chain(w, h, flat);
    std::cout << "Verified 12 chains, including odd sizes, seams, fractional LOD and quantization\n";
}
