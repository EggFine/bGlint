#include <algorithm>
#include <bglint/atlas.hpp>
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace bglint;
void check(bool b) {
    if (!b)
        throw std::runtime_error("Atlas invariant failed");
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
    std::vector<Texel> tex(16 * 8, {0, 0, -1, .2f});
    std::vector<std::uint16_t> ids(tex.size());
    for (unsigned i = 0; i < tex.size(); ++i) {
        if (i % 16 < 4) {
            ids[i] = 1;
            tex[i] = {.6f, 0, .8f, .15f};
        }
        if (i % 16 >= 12) {
            ids[i] = 4096;
            tex[i] = {-.6f, 0, .8f, .9f};
        }
    }
    const auto result = bakeAtlas(tex, ids, 16, 8);
    check(result.levels.size() == 3 && result.stop == AtlasStop::overlappingPadding);
    for (const auto& l : result.levels) {
        for (unsigned y = 0; y < l.height; ++y) {
            check(l.pixels[y * l.width + l.width / 4].roughness == .15f);
            check(l.pixels[y * l.width + l.width * 3 / 4 - 1].roughness == .9f);
        }
    }
    auto tight = bakeAtlas(tex, ids, 16, 8, {Method::box, 0});
    check(tight.levels.size() == 4 && tight.stop == AtlasStop::mixedFootprint);
    reject([&] { (void)bakeAtlas(tex, ids, 16, 8, {Method::fit, 5}); });
    reject([&] { (void)bakeAtlas(tex, ids, 16, 8, {Method::refine, 1}); });
    reject([&] { (void)bakeAtlas(tex, {}, 16, 8); });
    std::fill(ids.begin(), ids.end(), 0);
    reject([&] { (void)bakeAtlas(tex, ids, 16, 8); });
    // The center texel contributes half to each footprint at 5 -> 2.
    std::vector<Texel> strip(5);
    strip[1].roughness = 0;
    strip[2].roughness = 1;
    auto odd = bakeAtlas(strip, std::array<std::uint16_t, 5>{0, 1, 1, 0, 0}, 5, 1, {Method::box, 0});
    check(std::abs(odd.levels[1].pixels[0].roughness - 1.f / 3) < 1e-6f);
    check(odd.levels[1].pixels[1].roughness == 1.f && odd.levels.back().pixels[0].roughness == .5f);
    tex.assign(73 * 65, {});
    ids.assign(tex.size(), 1);
    for (unsigned i = 0; i < tex.size(); ++i)
        tex[i].x = .04f * (int(i % 15) - 7);
    for (auto mode : {Method::box, Method::fit, Method::vmf}) {
        const auto a = bake(tex, 73, 65, {mode, 1});
        const auto b = bakeAtlas(tex, ids, 73, 65, {mode, 1, 4});
        check(a.size() == b.levels.size() && b.stop == AtlasStop::complete);
        for (unsigned i = 0; i < a.size(); ++i)
            for (unsigned j = 0; j < a[i].pixels.size(); ++j)
                check(packSingle(a[i].pixels[j]) == packSingle(b.levels[i].pixels[j]));
    }
    // The line filter is bilinear on each of two independently padded levels.
    // Check every contributing neighbor at oblique orientations near both
    // chart boundaries, including positions close to the edge of a cell.
    constexpr unsigned w = 257, h = 129;
    tex.assign(w * h, {});
    ids.assign(tex.size(), 0);
    for (unsigned i = 0; i < tex.size(); ++i) {
        if (i % w < 49) {
            ids[i] = 1;
            tex[i].roughness = .25f;
        }
        if (i % w >= 199) {
            ids[i] = 2;
            tex[i].roughness = .75f;
        }
    }
    std::size_t tested = 0;
    for (unsigned taps : {1, 2, 3, 4, 8, 16}) {
        auto atlas = bakeAtlas(tex, ids, w, h, {Method::box, atlasPadding(taps), 3});
        check(atlas.levels.size() >= 3);
        for (auto& level : atlas.levels)
            for (int angle = 0; angle < 64; ++angle)
                for (bool right : {true, false})
                    for (double v : {.00001, .5, .9789})
                        for (unsigned i = 0; i < taps; ++i) {
                            const double a = angle * .098174770424681;
                            const double d = i - .5 * (taps - 1);
                            double u = (right ? 199.0001 : 48.9999) / w;
                            const double x = u * level.width - .5 + d * std::cos(a);
                            const double y = v * level.height - .5 + d * std::sin(a);
                            for (int dy : {0, 1})
                                for (int dx : {0, 1}) {
                                    auto ix =
                                        std::clamp(int(std::floor(x)) + dx, 0, int(level.width) - 1);
                                    auto iy =
                                        std::clamp(int(std::floor(y)) + dy, 0, int(level.height) - 1);
                                    check(level.pixels[iy * level.width + ix].roughness ==
                                          (right ? .75f : .25f));
                                    ++tested;
                                }
                        }
    }
    reject([] { (void)atlasPadding(17); });
    reject([] { (void)atlasPadding(0); });
    std::cout << tested << " bounded atlas taps, no chart contamination\n";
    std::cout << "Atlas checks passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
