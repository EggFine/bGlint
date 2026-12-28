#include <algorithm>
#include <bglint/ibl.hpp>
#include <cmath>
#include <iostream>
#include <numbers>
#include <stdexcept>

using namespace bglint;
void check(bool ok) {
    if (!ok)
        throw std::runtime_error("Environment test failed");
}
template <class F> void reject(F f) {
    try {
        f();
    } catch (const std::invalid_argument&) {
        return;
    }
    check(false);
}
int main() try {
    std::vector<Float3> white(8, {1, .5f, 2});
    Environment env(white, 4, 2);
    auto result = env.specular({0, 0, 1, 1}, {0, 0, 1});
    check(std::abs(result[0] - (1 - std::log(2.))) < 1e-6 && result[2] == 2 * result[0] &&
          result[1] == .5f * result[0]);
    check(env.specular({0, 0, 1, .5f}, {0, 0, -1}) == Float3{});
    for (float r : {.05f, .2f, .6f, 1.f}) {
        auto value = env.specular({0, 0, 1, r}, {1, 0, .4f}, .04f, 16384);
        check(value[0] > 0 && value[0] < 1 && std::isfinite(value[0]));
    }
    std::vector<Float3> gradient(32 * 16);
    for (unsigned i = 0; i < gradient.size(); ++i)
        gradient[i] = {.1f + float(i % 32) / 32, float(i / 32), .5f};
    Environment sky(gradient, 32, 16);
    auto left = sky.sample({-1, 1e-6f, 0}), right = sky.sample({-1, -1e-6f, 0});
    check(std::abs(left[0] - right[0]) < 1e-5 && sky.sample({0, 0, 1})[1] == 0 &&
          sky.sample({0, 0, -1})[1] == 15);
    // Independent uniform-solid-angle quadrature, r=1, normal view.
    std::array<double, 3> ref{};
    for (int y = 0; y < 128; ++y)
        for (int x = 0; x < 256; ++x) {
            const double z = (y + .5) / 128, theta = (x + .5) * 2 * std::numbers::pi / 256,
                         s = std::sqrt(1 - z * z);
            auto rgb = sky.sample({float(s * std::cos(theta)), float(s * std::sin(theta)), float(z)});
            for (int c = 0; c < 3; ++c)
                ref[c] += rgb[c] * z / (1 + z) / (128 * 256);
        }
    auto rgb = sky.specular({0, 0, 1, 1}, {0, 0, 1}, 1, 65536);
    for (int c = 0; c < 3; ++c)
        check(std::abs(ref[c] - rgb[c]) < .001);
    auto radial = sky.radial({128, 128, 255, 190}, {0, 0, 1});
    auto standard = sky.specular({1.f / 255, 1.f / 255, 1, 190.f / 255}, {0, 0, 1});
    check(std::abs(radial[0] - standard[0]) < 1.e-5);
    reject([&] { (void)env.sample({}); });
    reject([&] { (void)env.specular({}, {0, 0, 1}, 1, 0); });
    reject([&] { (void)env.specular({}, {0, 0, 1}, 2); });
    const AnisotropicTexel neutral{{128, 128, 255, 190}, {128, 128, 0, 255}};
    check(std::abs(sky.ellipse(neutral, {0, 0, 1})[0] - standard[0]) < 1.e-5);
    for (unsigned strength : {0u, 42u, 127u})
        for (unsigned r : {25u, 96u, 170u, 255u}) {
            const AnisotropicTexel test{{128, 128, 255, std::uint8_t(r)},
                                        {std::uint8_t(128 + strength), 128, 0, 255}};
            auto value = env.ellipse(test, {.8f, .2f, .5f}, 1, 8192);
            check(value[0] > 0 && value[0] <= 1.002f);
        }
    reject([&] { (void)env.ellipse(neutral, {0, 0, 1}, 1, 0); });
    white.back()[0] = -1;
    reject([&] { Environment bad(white, 4, 2); });
    std::cout << "IBL quadrature, furnace and seam checks passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
