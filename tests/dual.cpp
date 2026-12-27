#include <glintbake/dual.hpp>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
using namespace glintbake;
void check(bool b, const char* message) {
    if (!b)
        throw std::runtime_error(message);
}
template <class F> void reject(F f) {
    try {
        f();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("Expected invalid input to fail");
}
constexpr Texel left{-.14f, 0, .99f, .27f}, right{.14f, 0, .99f, .27f};
void twin() {
    std::vector<Texel> pixels{left, right};
    const auto p = bakeDual(pixels, 2, 1).mips.at(0).pixels.at(0);
    check(p.split() && p.first.x * p.second.x < -.018f, "Missing opposing slopes");
    check(p.storedError < p.singleError * .1f, "Expected a strong local improvement");
    const auto data = packDual(p);
    check(data[0][3] + data[1][3] == 255 && std::abs(int(data[0][3]) - 128) <= 1, "Unbalanced pair");
    const auto off = bakeDual(pixels, 2, 1, {1, 1}).mips.at(0).pixels.at(0);
    check(!off.split() && off.first.x == off.second.x && off.weight == .5f, "Disabled split");
    pixels = {{0, 0, 1, .18f}, {0, 0, 1, .62f}};
    const auto gloss = bakeDual(pixels, 1, 2).mips.at(0).pixels.at(0);
    check(gloss.split() && std::abs(gloss.first.roughness - gloss.second.roughness) > .4f,
          "Roughness-only mixture lost");
}
void odd() {
    // The central source column contributes 1/5 to each of two footprints.
    std::vector<Texel> pixels{left, left, right, left, left};
    const auto chain = bakeDual(pixels, 5, 1);
    check(chain.mips.size() == 2 && chain.mips.front().width == 2, "Unexpected odd chain");
    for (const auto& l : chain.mips)
        for (const auto& p : l.pixels) {
            const auto w = p.first.x > 0 ? p.weight : 1 - p.weight;
            check(p.split() && std::abs(w - .2f) < 1e-5f, "Incorrect fractional footprint weights");
        }
    pixels.assign(5, {.1f, 0, .9f, .01f});
    const auto flat = bakeDual(pixels, 1, 5);
    for (const auto& l : flat.mips)
        for (const auto& p : l.pixels)
            check(!p.split() && p.first.roughness == .01f && p.second.roughness == .01f,
                  "Flat changed");
    const auto base = bakeDual(std::span(pixels).first(1), 1, 1);
    check(base.base.pixels.size() == 1 && base.mips.empty(), "Unexpected 1x1 mip");
}
void coherence() {
    std::vector<Texel> pixels;
    for (unsigned y = 0; y < 64; ++y) {
        for (unsigned x = 0; x < 128; ++x) {
            // Adjacent footprints present the same populations in reversed order.
            pixels.push_back(((x / 2 + y / 2 + x) % 2) ? left : right);
        }
    }
    const auto chain = bakeDual(pixels, 128, 64, {1});
    const auto parallel = bakeDual(pixels, 128, 64, {4});
    const auto label = chain.mips.back().pixels.front().first.x;
    for (std::size_t i = 0; i < chain.mips.size(); ++i) {
        const auto& level = chain.mips[i];
        for (std::size_t j = 0; j < level.pixels.size(); ++j) {
            const auto& p = level.pixels[j];
            check(p.split() && label * p.first.x > 0, "Layer swaps within or between mip levels");
            check(packDual(p) == packDual(parallel.mips.at(i).pixels.at(j)),
                  "Worker count changed output");
        }
    }
}
void bounds() {
    std::vector<Texel> pixels;
    for (int i = 0; i < 69 * 67; ++i)
        pixels.push_back(
            {float(i % 23 - 11) * .12f, float(i % 19 - 9) * .1f, .1f, float(i % 17) / 16.f});
    auto chain = bakeDual(pixels, 69, 67, {4});
    for (const auto& l : chain.mips) {
        for (const auto& p : l.pixels) {
            check(std::isfinite(p.singleError) && p.storedError >= 0 && p.storedError <= p.singleError,
                  "Nonfinite or increasing probe error");
            check(!p.split() || p.storedError <= .9f * p.singleError, "Gain threshold failed");
            for (auto n : {p.first, p.second})
                check(n.z >= 0 && std::abs(n.x * n.x + n.y * n.y + n.z * n.z - 1) < 1e-5f &&
                          n.roughness >= 0 && n.roughness <= 1,
                      "Invalid lobe");
            const auto packed = packDual(p);
            check(packed[0][3] + packed[1][3] == 255, "Non-unit weight sum");
        }
    }
    reject([&] { (void)bakeDual(pixels, 69, 67, {1, std::numeric_limits<float>::quiet_NaN()}); });
    reject([&] { (void)bakeDual(pixels, 69, 67, {2, 1.2f}); });
    reject([&] { (void)bakeDual(pixels, 0, 0); });
    pixels[42].z = -1;
    reject([&] { (void)bakeDual(pixels, 69, 67); });
}
} // namespace
int main() try {
    twin();
    odd();
    coherence();
    bounds();
    std::cout << "Dual lobe checks passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
