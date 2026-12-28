#include <bglint/bake.hpp>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace bglint;
namespace {
void check(bool condition, const char* explanation) {
    if (!condition)
        throw std::runtime_error(explanation);
}
bool close(double a, double b) {
    return std::abs(a - b) < 1e-6;
}
template <class F> void reject(F action) {
    try {
        action();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("invalid arguments were accepted");
}

void flat() {
    for (auto method : {Method::box, Method::vmf, Method::fit}) {
        for (const auto& [w, h] : {std::pair{1u, 1u}, {1u, 17u}, {13u, 1u}, {7u, 11u}, {8u, 4u}}) {
            for (float r : {0.f, .013f, .48f, 1.f}) {
                const std::vector<Texel> input(w * h, {3, 0, 4, r});
                auto mips = bake(input, w, h, {method});
                unsigned width = w, height = h;
                for (const auto& m : mips) {
                    check(m.width == width && m.height == height && m.pixels.size() == width * height,
                          "wrong mip dimensions");
                    for (auto p : m.pixels) {
                        check(close(p.x, .6) && close(p.y, 0) && close(p.z, .8), "flat normal changed");
                        check(close(p.roughness, r), "flat material changed");
                    }
                    width = std::max(1u, width / 2);
                    height = std::max(1u, height / 2);
                }
                check(mips.back().pixels.size() == 1, "missing terminal level");
                check(mips.size() == 1 || mips[mips.size() - 2].pixels.size() > 1,
                      "duplicate terminal level");
            }
        }
    }
}
void footprint() {
    std::vector<Texel> p(15, {0, 0, 1, 0});
    p.back().roughness = 1;
    auto levels = bake(p, 5, 3, {Method::box});
    check(levels.size() == 3, "5x3 chain size");
    check(close(levels[1].pixels[0].roughness, 0), "unrelated footprint affected");
    check(close(levels[1].pixels[1].roughness, 2. / 15), "lost last column or row");
    check(close(levels[2].pixels[0].roughness, 1. / 15), "wrong source area");
    p.assign(5, {0, 0, 1, 0});
    p[2].roughness = 1;
    levels = bake(p, 5, 1, {Method::box});
    for (auto t : levels[1].pixels)
        check(close(t.roughness, .2), "center texel must be split across outputs");
}
void spread() {
    const std::vector<Texel> p{{.2f, 0, 1, .2f}, {-.2f, 0, 1, .2f}};
    for (auto method : {Method::box, Method::vmf, Method::fit}) {
        auto levels = bake(p, 2, 1, {method});
        const auto t = levels.back().pixels[0];
        check(close(t.x, 0) && close(t.z, 1), "tilts must cancel");
        check(method == Method::box ? close(t.roughness, .2) : t.roughness > .2f,
              "lost normal variance");
        check(close(levels[0].pixels[0].roughness, .2), "level zero was filtered");
    }
    const std::vector<Texel> opposed{{1, 0, 0, 0}, {-1, 0, 0, 0}};
    for (auto method : {Method::box, Method::vmf, Method::fit}) {
        const auto p0 = bake(opposed, 2, 1, {method}).back().pixels[0];
        check(close(p0.z, 1) && p0.roughness >= 0 && p0.roughness <= 1, "bad degenerate footprint");
    }
}
void parallel(unsigned w, unsigned h) {
    std::vector<Texel> p;
    for (int i = 0; i < int(w * h); ++i)
        p.push_back({float(i % 19 - 9) * .015f, float(i % 13 - 6) * .019f, 1, float(i % 43) / 42});
    auto serial = bake(p, w, h, {Method::fit, 1});
    auto multi = bake(p, w, h, {Method::fit, 4});
    check(serial.size() == multi.size(), "worker count changed level count");
    for (std::size_t l = 0; l < serial.size(); ++l) {
        const auto& a = serial[l].pixels;
        const auto& b = multi[l].pixels;
        check(a.size() == b.size(), "worker count changed pixel count");
        for (std::size_t i = 0; i < a.size(); ++i) {
            const auto s = a[i], t = b[i];
            check(s.x == t.x && s.y == t.y && s.z == t.z && s.roughness == t.roughness,
                  "worker count changed result");
            check(close(t.x * t.x + t.y * t.y + t.z * t.z, 1) && t.roughness >= 0 && t.roughness <= 1,
                  "invalid texel");
        }
    }
}
void owned() {
    for (auto method : {Method::box, Method::vmf, Method::fit, Method::refine, Method::joint}) {
        Level input{3, 1, {{0, 0, 3, .2f}, {.2f, 0, 1, .6f}, {2, 0, 1, .1f}}};
        const auto* ptr = input.pixels.data();
        const auto copy = bake(input.pixels, 3, 1, {method, 1});
        const auto moved = bakeOwned(std::move(input), {method, 1});
        check(moved.front().pixels.data() == ptr && moved.size() == copy.size(), "mip zero was copied");
        for (std::size_t i = 0; i < copy.size(); ++i)
            for (std::size_t j = 0; j < copy[i].pixels.size(); ++j)
                check(packSingle(moved[i].pixels.at(j)) == packSingle(copy[i].pixels.at(j)),
                      "ownership changed mip");
    }
    reject([] { (void)bakeOwned({1, 2, {{}}}); });
    reject([] { (void)bakeOwned({1, 1, {{0, 0, -1, .5f}}}); });
}
void invalid() {
    const auto nan = std::numeric_limits<float>::quiet_NaN();
    reject([] { (void)bake({}, 0, 1); });
    reject([] { (void)bake({}, 1, 1); });
    reject([] { (void)bake({}, 65536, 65536); });
    for (auto p : std::vector<Texel>{{0, 0, 0, .1f},
                                     {0, 0, -1, .2f},
                                     {0, 0, 1, nan},
                                     {0, 0, 1, 1.1f},
                                     {nan, 1, 1, .2f},
                                     {0, 0, 1, -.1f}}) {
        reject([p] { (void)bake(std::span(&p, 1), 1, 1); });
    }
}
} // namespace

int main() try {
    flat();
    footprint();
    spread();
    parallel(65, 64);
    parallel(4097, 1);
    parallel(1, 4097);
    owned();
    invalid();
    std::cout << "All core checks passed.\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
