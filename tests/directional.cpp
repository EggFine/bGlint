#include <algorithm>
#include <bglint/directional.hpp>
#include <cmath>
#include <iostream>
#include <numbers>
#include <stdexcept>

using namespace bglint;
namespace {
void check(bool condition, const char* message) {
    if (!condition)
        throw std::runtime_error(message);
}
template <typename F> void rejects(F f) {
    try {
        f();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("Accepted incomplete directional input");
}

// Independent scalar Smith form for the eight azimuths of a flat material.
// Enumerate all roughness codes instead of using the production inverse table.
double signal(double x, double y, double z, double r, double azimuth) {
    auto cosine = [&](double degrees) {
        const double t = degrees * std::numbers::pi / 180;
        return z * std::cos(t) + (x * std::cos(azimuth) + y * std::sin(azimuth)) * std::sin(t);
    };
    double nv = cosine(70), nl = cosine(50), nh = cosine(60);
    if (std::min({nv, nl, nh}) <= 0)
        return 0;
    double a = std::pow(std::max(.075, r), 4);
    const auto smith = [a](double c) { return std::sqrt(1 + a * (1 / (c * c) - 1)); };
    const double d = a / (std::numbers::pi * std::pow(1 + (a - 1) * nh * nh, 2));
    return d / (2 * nv * (smith(nv) + smith(nl)));
}

void reference() {
    std::vector<Texel> src;
    for (float x : {.04f, .28f, .57f}) {
        for (float sign : {-1.f, 1.f})
            src.push_back({sign * x, 0, std::sqrt(1 - x * x), .2f + .63f * x});
    }
    const auto result = bakeDirectional(src, 3, 2, 1);
    check(result.levels.size() == 2, "Unexpected level count");
    double target = 0;
    for (int j = 0; j < 8; ++j) {
        double sum = 0;
        for (auto p : src)
            sum += signal(p.x, p.y, p.z, p.roughness, j * std::numbers::pi / 4);
        target += std::log1p(sum / src.size()) / 8;
    }
    int best = 0;
    double loss = 1e8;
    for (int i = 19; i <= 255; ++i) {
        double error = std::abs(std::log1p(signal(0, 0, 1, i / 255., 0)) - target);
        if (error < loss) {
            loss = error;
            best = i;
        }
    }
    const auto code = result.levels.back().pixels.front();
    check(code[2] == best && code[2] != code[3], "Tail differs from exhaustive inversion");
}

void invariants() {
    const auto one = bakeDirectional(std::array{Texel{0, 0, 1, 0}}, 1, 1);
    check(one.levels.size() == 1 && one.levels.front().pixels[0] == RGBA8{128, 128, 0, 0},
          "Wrong base");
    for (unsigned w : {1u, 9u}) {
        auto flat = bakeDirectional(std::vector<Texel>(w * 5, {0, 0, 1, .6f}), w, 5, 1);
        for (auto& level : flat.levels)
            for (auto code : level.pixels)
                check(code[2] == 153 && code[3] == 153, "Constant field changed");
    }
    std::vector<Texel> field;
    for (int i = 0; i < 65 * 65; ++i)
        field.push_back({float(i % 7 - 3) * .11f, float(i % 11 - 5) * .07f, 1, .17f + (i % 8) * .09f});
    auto chain = bakeAdaptive(field, 65, 65, {{1}, false});
    const auto a = makeDirectional(chain, 1), b = makeDirectional(chain, 4);
    const auto nearMips = chain.singleMips(a.peak);
    check(a.levels.size() == 7 && a.peak == chain.assessment.single, "Incorrect source");
    for (std::size_t i = 0; i < a.levels.size(); ++i) {
        const auto& level = a.levels[i];
        check(level.pixels == b.levels[i].pixels, "Thread-dependent directional bake");
        const auto& mean = i ? chain.vmfMips[i - 1] : chain.dual.base;
        const auto& peak = i ? nearMips[i - 1] : chain.dual.base;
        for (std::size_t k = 0; k < level.pixels.size(); ++k) {
            const auto code = level.pixels[k], xy = packSingle(mean.pixels[k]);
            check(code[0] == xy[0] && code[1] == xy[1] && code[3] == packSingle(peak.pixels[k])[3],
                  "Unexpected channel");
            check(i || code[2] == code[3], "Two roughnesses at level 0");
        }
    }
    const auto radial = makeRadial(chain, 3);
    const auto audit = auditRadial(chain, radial);
    check(audit.directions == 16 && audit.risky <= 16 && std::isfinite(audit.worstIncrease),
          "Audit failure");
    rejects([&] { (void)auditRadial(chain, a); });
    const auto serial = bakeRadial(field, 65, 65, 1);
    check(radial.layout == DirectionalLayout::radial && a.layout == DirectionalLayout::xy, "Tag");
    for (std::size_t j = 0; j < radial.levels.size(); ++j) {
        const auto& packed = radial.levels[j].pixels;
        check(packed == serial.levels[j].pixels, "Radial thread mismatch");
        for (std::size_t i = 0; i < packed.size(); ++i) {
            const auto source = packSingle((j ? nearMips[j - 1] : chain.dual.base).pixels[i]);
            const auto drop = std::clamp(int(source[3]) - int(a.levels[j].pixels[i][2]), 0, 102);
            check(packed[i][3] == source[3], "Radial changed peak");
            for (int c = 0; c < 3; ++c)
                check(std::abs(packed[i][c] - (127.5 + (source[c] - 127.5) * (1 - drop / 255.))) <=
                          .500001,
                      "Radial direction mismatch");
        }
    }
    check(radialRoughness(.5f, .5f, .5f, .7f) == .7f, "Wide separation");
    check(radialRoughness(.9f, 1.f, .5f, .7f) == .7f, "Peak");
    check(std::abs(radialRoughness(.4f, 1.f, .5f, .7f) - .513f) < 1.e-6f, "Bounded tail");
    for (int i = 0; i < 1000; ++i) {
        const float x = i / 1000.f;
        const float y = radialRoughness(.5f, x, .68f, .19f);
        check(y >= 0 && y <= .19f && y - radialRoughness(.5f, x + .001f, .68f, .19f) < .001f,
              "Continuity");
    }
    chain.assessment.guarded = false;
    rejects([&] { (void)makeRadial(chain); });
    rejects([&] { (void)makeDirectional(chain); });
    chain.assessment.guarded = true;
    chain.vmfMips[0].pixels.pop_back();
    rejects([&] { (void)makeDirectional(chain); });
    rejects([&] { (void)bakeDirectional(field, 2, 2); });
}

void interpolation() {
    check(directionalRoughness(.7f, .2f, .6f) == .2f && directionalRoughness(.87f, .2f, .6f) == .6f,
          "Transition limits");
    float last = 0;
    for (int i = -100; i <= 100; ++i) {
        float value = directionalRoughness(i * .01f, .2f, .6f);
        check(value >= last && value >= .2f && value <= .6f, "Non-monotone transition");
        last = value;
    }
    const float mid = (std::numbers::sqrt2_v<float> + std::numbers::sqrt3_v<float>) / 4;
    check(std::abs(directionalRoughness(mid, .7f, .1f) - .4f) < 1e-6f, "Wrong midpoint");
}
} // namespace
int main() try {
    reference();
    interpolation();
    invariants();
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
