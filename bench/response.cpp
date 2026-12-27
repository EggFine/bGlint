// This executable calls only the public library. Its evaluator uses a
// separate Smith G2 formulation and light/view sets excluded from the fit.
#include <glintbake/dual.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <numbers>
#include <stdexcept>
#include <string_view>

namespace {
using namespace glintbake;
constexpr double pi = std::numbers::pi;
constexpr double degree = pi / 180;
struct Direction {
    double x, y, z;
};
Direction polar(double tilt, double phi) {
    return {std::sin(tilt) * std::cos(phi), std::sin(tilt) * std::sin(phi), std::cos(tilt)};
}
double dot(Direction u, Direction v) {
    return u.x * v.x + u.y * v.y + u.z * v.z;
}

struct Probe {
    Direction v, h, l;
    Probe(Direction view, double tilt, double azimuth) : v(view), h(polar(tilt, azimuth)) {
        const double k = 2 * dot(h, v);
        l = {k * h.x - v.x, k * h.y - v.y, k * h.z - v.z};
    }
    double radiance(Texel p) const {
        const Direction n{p.x, p.y, p.z};
        const double nv = dot(n, v), nl = dot(n, l), nh = dot(n, h);
        if (nv <= 0 || nl <= 0 || nh <= 0)
            return 0;
        const double r = std::max(double(p.roughness), .075);
        const double a2 = r * r * r * r;
        const double d = 1 + (a2 - 1) * std::min(nh * nh, 1.0);
        const double ndf = a2 / (pi * d * d);
        auto factor = [a2](double c) { return std::sqrt(1 + a2 * (1 / (c * c) - 1)); };
        const double g2 = 2 / (factor(nv) + factor(nl));
        return ndf * g2 / (4 * nv);
    }
};

struct Case {
    std::string_view name;
    std::vector<Texel> samples;
};
Case material(std::string_view name) {
    // Sand and grooves have equal mean normal length but different distributions.
    std::vector<Texel> out;
    std::array<double, 32> q{};
    double mean = 0;
    for (int i = 0; i < 32; ++i) {
        q[i] = -std::log(1 - (i + .5) / 32);
        mean += q[i] / 32;
    }
    for (int i = 0; i < 32; ++i) {
        double z = 1, phi = i * pi * .61803398875;
        float roughness = .27f;
        if (name == "sand" || name == "matte") {
            z = 1 - (1 - std::cos(8 * degree)) * q[i] / mean;
            if (name == "matte")
                roughness = .72f;
        } else if (name == "grooves") {
            phi = 0;
            z = std::cos(8 * degree);
        } else if (name == "mixed-gloss") {
            roughness = i % 2 == 0 ? .18f : .62f;
        }
        const auto n = polar(std::acos(z), phi);
        for (const float sign : {-1.f, 1.f})
            out.push_back({sign * float(n.x), sign * float(n.y), float(n.z), roughness});
    }
    return {name, out};
}

double response(const Probe& probe, DualTexel reduced) {
    return reduced.weight * probe.radiance(reduced.first) +
           (1 - double(reduced.weight)) * probe.radiance(reduced.second);
}

double residual(const Probe& probe, const Level& base, DualTexel reduced) {
    double exact = 0;
    for (auto p : base.pixels)
        exact += probe.radiance(p);
    return std::log1p(response(probe, reduced)) - std::log1p(exact / double(base.pixels.size()));
}
struct Score {
    double spatial, sweep;
};
Score measure(const Level& base, DualTexel t) {
    double spatial = 0, sweep = 0;
    unsigned probes = 0, steps = 0;
    for (auto view : {polar(11 * degree, 24 * degree), polar(42 * degree, 65 * degree)}) {
        for (auto theta : {.75, 2.25, 4.25, 6.5, 9.5, 13., 17., 22.}) {
            for (int j = 0; j < 12; ++j) {
                const auto e = residual(Probe(view, theta * degree, (j + .37) * 2 * pi / 12), base, t);
                spatial += e * e;
                ++probes;
            }
        }
        double prev = 0;
        for (int i = 0; i <= 240; ++i) {
            const double e = residual(Probe(view, (i - 120) * .18 * degree, 0), base, t);
            if (i) {
                sweep += (e - prev) * (e - prev);
                ++steps;
            }
            prev = e;
        }
    }
    return {std::sqrt(spatial / probes), std::sqrt(sweep / steps)};
}
Score measure(const Case& c, Method method) {
    const auto chain = bake(c.samples, 8, 8, {method, 1});
    const auto t = chain.back().pixels[0];
    return measure(chain.front(), {t, t});
}

Score measureDual(const Case& c) {
    const auto chain = bakeDual(c.samples, 8, 8, {1});
    return measure(chain.base, chain.mips.back().pixels[0]);
}

// A separate face-on light sweep for the README. Keep linear values in the CSV.
void profiles() {
    std::cout << "surface,light_deg,reference,box,vmf,fit,dual\n" << std::setprecision(10);
    for (auto name : {"sand", "grooves"}) {
        const auto mat = material(name);
        const auto box = bake(mat.samples, 8, 8, {Method::box, 1});
        const auto vmf = bake(mat.samples, 8, 8, {Method::vmf, 1});
        const auto fitted = bake(mat.samples, 8, 8, {Method::fit, 1});
        const auto dual = bakeDual(mat.samples, 8, 8, {1});
        for (int i = -200; i <= 200; ++i) {
            const Probe p({0, 0, 1}, i * .1 * degree, 0);
            double exact = 0;
            for (auto n : box.front().pixels)
                exact += p.radiance(n);
            std::cout << name << ',' << i * .2 << ',' << exact / 64;
            for (const auto* chain : {&box, &vmf, &fitted})
                std::cout << ',' << p.radiance(chain->back().pixels[0]);
            std::cout << ',' << response(p, dual.mips.back().pixels[0]) << '\n';
        }
    }
}
} // namespace

int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--profiles") {
        profiles();
        return 0;
    }
    const bool check = argc == 2 && std::string_view(argv[1]) == "--check";
    if (argc > 1 && !check)
        throw std::invalid_argument("Usage: glintbake_bench [--check|--profiles]");
    std::cout << "surface,method,log_rmse,sweep_delta_rmse\n" << std::fixed << std::setprecision(6);
    for (auto name : {"flat", "sand", "grooves", "mixed-gloss", "matte"}) {
        const auto mat = material(name);
        const std::array scores{measure(mat, Method::box), measure(mat, Method::vmf),
                                measure(mat, Method::fit), measureDual(mat)};
        unsigned idx = 0;
        for (auto method : {"box", "vmf", "fit", "dual"}) {
            auto [spatial, sweep] = scores[idx++];
            if (!std::isfinite(spatial) || !std::isfinite(sweep))
                throw std::runtime_error("Invalid score");
            std::cout << name << ',' << method << ',' << spatial << ',' << sweep << '\n';
            if (check && mat.name == "flat" && (spatial > 1e-6 || sweep > 1e-6))
                throw std::runtime_error("A constant surface must be preserved");
        }
        if (check && (mat.name == "grooves" || mat.name == "mixed-gloss") &&
            !(scores[3].spatial < .025 * scores[2].spatial && scores[3].sweep < .025 * scores[2].sweep))
            throw std::runtime_error("Lost two-component response");
        if (check && mat.name == "sand" &&
            !(scores[2].spatial < scores[1].spatial && scores[2].spatial < scores[0].spatial &&
              scores[2].sweep < scores[0].sweep))
            throw std::runtime_error("Sand reference regression");
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
