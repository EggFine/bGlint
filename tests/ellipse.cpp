#include "probes.hpp"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>
using namespace bglint;
static void check(bool ok) {
    if (!ok)
        throw std::runtime_error("ellipse check failed");
}
int main(int argc, char** argv) {
    if (argc == 2 && std::string_view(argv[1]) == "--reference") {
        std::cout << std::setprecision(15);
        for (auto p : lightingProbes()) {
            for (auto a : {p.material.material, p.material.stretch})
                for (auto c : a)
                    std::cout << int(c) / 255.0 << ' ';
            for (auto a : {p.view, p.light})
                std::cout << a[0] << ' ' << a[1] << ' ' << a[2] << " 0 ";
            std::cout << anisotropicResponse(p.material, p.view, p.light) << '\n';
        }
        std::vector<Texel> input;
        for (unsigned i = 0; i < 32 * 8; ++i)
            input.push_back(
                {float(int(i % 19) - 9) / 32, float(int(i % 17) - 8) / 16, 1, float(i % 91) / 91});
        for (const auto& level : bake(input, 32, 8, {Method::vmf}))
            for (auto p : level.pixels)
                std::cout << p.x << ' ' << p.y << ' ' << p.z << ' ' << p.roughness << '\n';
        return 0;
    }
    std::vector<Texel> tile(15);
    auto flat = bakeAnisotropic(tile, 5, 3);
    check(flat.size() == 3 && flat[1].width == 2 && flat.back().height == 1);
    for (auto& l : flat)
        for (auto p : l.pixels)
            check(p.stretch == RGBA8{128, 128, 0, 255});
    double isotropic = 0, ellipse = 0;
    for (float turn : {0.f, .46f, 1.57f, 2.13f}) {
        std::vector<Texel> input;
        // Grooves spanning eight slope bins. Evaluate intermediate azimuths
        // and elevations that the 16-direction fit did not see.
        for (int j = 0; j < 8; ++j)
            for (int i = 0; i < 8; ++i) {
                const float x = (float(i) - 3.5f) * .062f;
                input.push_back({x * std::cos(turn), x * std::sin(turn), std::sqrt(1 - x * x), .31f});
            }
        auto baked = bakeAnisotropic(input, 8, 8, 1);
        auto p = baked.back().pixels.front(), mono = p;
        mono.stretch = {128, 128, 0, 255};
        check((p.stretch[0] - 128) * std::cos(2 * turn) + (p.stretch[1] - 128) * std::sin(2 * turn) >
              0);
        for (int j = 0; j < 32; ++j)
            for (float a : {.15f, .41f, .72f}) {
                const float phi = .107f + .19634954f * j;
                std::array<float, 3> v{0, 0, 1},
                    l{std::sin(a) * std::cos(phi), std::sin(a) * std::sin(phi), std::cos(a)};
                double truth = 0;
                for (auto s : baked[0].pixels)
                    truth += anisotropicResponse(s, v, l) / 64;
                auto loss = [&](auto m) {
                    auto e = std::log1p(anisotropicResponse(m, v, l)) - std::log1p(truth);
                    return e * e;
                };
                isotropic += loss(mono);
                ellipse += loss(p);
            }
    }
    std::cout << "384 probes: " << std::sqrt(isotropic / 384) << " -> " << std::sqrt(ellipse / 384)
              << std::endl;
    check(ellipse < isotropic);
    check(anisotropicResponse(flat[0].pixels[0], {0, 0, 1}, {0, 0, -1}) == 0);
}
