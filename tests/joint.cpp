#include "sampling.hpp"
#include <glintbake/adaptive.hpp>
#include <iostream>
#include <stdexcept>

namespace {
using namespace glintbake;
using namespace glintbake::detail;
void check(bool ok, const char* message) {
    if (!ok)
        throw std::runtime_error(message);
}

void derivatives() {
    // Differentiate after filtering. The source RGB vector has length other
    // than one, so omitting the normalization derivative fails this check.
    for (auto light : {Light(0, 1, 70), Light(57, -29, 47), Light(25, 42, 88), Light(4, 65, 140)}) {
        for (const double r : {.09, .18, .38, .64, .89}) {
            for (const Vec n : {Vec{.16, -.1, .84}, Vec{-.003, .01, .97}, Vec{.6, .44, .71}}) {
                auto eval = [&](Vec m) { return std::log1p(light.response(m * (1 / m.length()), r)); };
                const auto g = gradient({(n + Vec{1, 1, 1}) * 127.5, r * 255.}, light, .25);
                check(std::abs(g.normal.dot(n)) < 1e-9, "Radial gradient for normalized RGB");
                for (const Vec dir : {Vec{1, 0, 0}, Vec{0, 1, 0}, Vec{0, 0, 1}, Vec{.3, -.69, .2}}) {
                    // A five-point stencil avoids cancellation on narrow, bright peaks.
                    const double eps = 1e-5;
                    auto diff = [&](double h) { return eval(n + dir * h) - eval(n + dir * (-h)); };
                    const double numerical = (8 * diff(eps) - diff(2 * eps)) / (12 * eps);
                    check(std::abs(numerical - g.normal.dot(dir)) < 4e-6 * (1 + std::abs(numerical)),
                          "Normal gradient disagrees with finite differences");
                }
            }
        }
    }
}
Vec decoded(RGBA8 color) {
    Sample s;
    s.add(color, 1.);
    return s.normalRGB();
}
template <class F> void rejects(F fn) {
    try {
        fn();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("Expected invalid single layer request to fail");
}
void chain(unsigned w, unsigned h) {
    std::vector<Texel> pixels;
    for (unsigned y = 0; y < h; ++y)
        for (unsigned x = 0; x < w; ++x) {
            const auto i = y * w + x;
            pixels.push_back({float(.22 * std::sin(.17 * x) + .13 * std::sin(.9 * y)),
                              float(.26 * std::cos(.22 * y + .57 * x)), i % 101 == 0 ? .0001f : 1.f,
                              float((i * 61) % 100) / 99});
        }
    auto base = bake(pixels, w, h);
    auto serial = bake(pixels, w, h, {Method::joint, 1});
    auto adaptive = bakeAdaptive(pixels, w, h, {{3}, false});
    auto both = bakeAdaptive(pixels, w, h, {{4}, true});
    check(adaptive.assessment.testedJoint && both.assessment.testedJoint, "Missing joint evaluation");
    check(adaptive.assessment.selected == both.assessment.single &&
              adaptive.assessment.joint.motion == both.assessment.joint.motion &&
              adaptive.assessment.joint.highlight == both.assessment.joint.highlight,
          "Worker or layer count changed single-layer scores");
    auto lean = adaptive.singleMips(Choice::joint);
    auto rich = both.singleMips(Choice::joint);
    bool changed = false;
    for (std::size_t l = 0; l < base.size(); ++l) {
        for (std::size_t i = 0; i < base[l].pixels.size(); ++i) {
            auto p = base[l].pixels[i], q = serial[l].pixels[i];
            auto a = packSingle(p), b = packSingle(q);
            check(std::abs(normal(q).length() - 1.) < 1e-6 && q.z >= 0 && q.roughness >= 0 &&
                      q.roughness <= 1,
                  "Joint solver violated the upper hemisphere");
            if (l == 0) {
                check(a == b && a == packSingle(both.dual.base.pixels[i]), "Base layer was modified");
                continue;
            }
            check(b == packSingle(lean[l - 1].pixels[i]) && b == packSingle(rich[l - 1].pixels[i]),
                  "Packed results depend on scheduling or budget");
            changed |= !std::equal(a.begin(), a.begin() + 3, b.begin());
            const auto cutoff = std::cos(std::numbers::pi / 60);
            check(normal(p).dot(normal(q)) >= cutoff - 2e-7 &&
                      decoded(a).dot(decoded(b)) >= cutoff - 1e-12,
                  "Quantized normal exceeded 3 degrees");
            check(std::abs(int(a[3]) - int(b[3])) <= 16, "Roughness step out of bounds");
        }
    }
    if (w * h > 4000)
        check(changed, "Missing directional correction");
    rejects([&] { (void)both.singleMips(Choice::dual); });
}
void flat() {
    std::vector<Texel> pixels(64 * 64, {.2f, -.3f, .9f, .2f});
    for (unsigned i = 0; i < pixels.size(); ++i)
        pixels[i].roughness = .13f + .11f * (i % 7);
    auto a = bakeAdaptive(pixels, 64, 64, {{1}, false});
    auto b = bakeAdaptive(pixels, 64, 64, {{2}, false, false});
    check(b.jointMips.empty() && !b.assessment.testedJoint, "Disabled method still ran");
    rejects([&] { (void)b.singleMips(Choice::joint); });
    check(a.assessment.selected == b.assessment.selected && a.assessment.selected != Choice::joint,
          "Joint fit manufactured detail on a flat surface");
    for (std::size_t i = 0; i < a.jointMips.size(); ++i)
        for (std::size_t j = 0; j < a.jointMips[i].pixels.size(); ++j)
            check(packSingle(a.jointMips[i].pixels[j]) == packSingle(b.refinedMips[i].pixels[j]),
                  "Flat normal shortcut changed a code");
}
} // namespace

int main() try {
    derivatives();
    chain(1, 1);
    chain(3, 9);
    chain(97, 101);
    chain(513, 11);
    chain(1, 4103);
    chain(4097, 1);
    flat();
    std::cout << "Joint checks passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
