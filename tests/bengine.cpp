// Optional, isolated integration test. The engine's encoder is linked only
// into this test executable. The scene, shader and cache stay untouched.
#include <Assets/TextureCook.hpp>
#include <glintbake/bake.hpp>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>

namespace {
std::uint8_t unorm(float v) {
    return static_cast<std::uint8_t>(std::lround(std::clamp(v, 0.f, 1.f) * 255));
}

// This fixture has a constant metallic mask, occlusion and opacity.
// General assets must filter those original channels independently.
constexpr std::uint8_t occlusion = 221, metal = 152;
void append(const glintbake::Level& src, be::Texture& normal, be::Texture& mr) {
    auto& nbytes = normal.levels.emplace_back();
    auto& mbytes = mr.levels.emplace_back();
    for (unsigned y = 0; y < src.height; y += 4) {
        for (unsigned x = 0; x < src.width; x += 4) {
            be::Block ns{}, ms{};
            for (unsigned i = 0; i < 16; ++i) {
                const auto row = std::min(y + i / 4, src.height - 1);
                const auto col = std::min(x + i % 4, src.width - 1);
                const auto p = src.pixels[row * src.width + col];
                ns[i * 4] = unorm(.5f * p.x + .5f);
                ns[i * 4 + 1] = unorm(.5f * p.y + .5f);
                ms[i * 4] = occlusion;
                ms[i * 4 + 1] = unorm(p.roughness);
                ms[i * 4 + 2] = metal;
                ms[i * 4 + 3] = 255;
            }
            const auto n = be::encodeBc5(ns), m = be::encodeBc7(ms);
            nbytes.insert(nbytes.end(), n.begin(), n.end());
            mbytes.insert(mbytes.end(), m.begin(), m.end());
        }
    }
}
void compare(unsigned w, unsigned h) {
    be::Texture rawN, rawMR;
    rawN.width = rawMR.width = w;
    rawN.height = rawMR.height = h;
    std::vector<glintbake::Texel> samples;
    for (unsigned i = 0; i < w * h; ++i) {
        const auto x = std::uint8_t(i % 2 ? 148 : 107);
        rawN.rgba.insert(rawN.rgba.end(), {x, 128, 253, 255});
        rawMR.rgba.insert(rawMR.rgba.end(), {occlusion, 69, metal, 255});
        samples.push_back({x / 127.5f - 1, 128 / 127.5f - 1, 253 / 127.5f - 1, 69 / 255.f});
    }
    be::cookTexture(rawN, be::TextureUse::Normal);
    be::cookTexture(rawMR, be::TextureUse::Data);
    be::Texture normal, mr;
    normal.width = mr.width = w;
    normal.height = mr.height = h;
    normal.format = be::TextureFormat::BC5;
    mr.format = be::TextureFormat::BC7;
    const auto chain = glintbake::bake(samples, w, h);
    for (const auto& level : chain)
        append(level, normal, mr);
    const auto bytes = be::textureBytes(normal) + be::textureBytes(mr);
    const auto stock = be::textureBytes(rawN) + be::textureBytes(rawMR);
    if (bytes != stock || normal.levels.size() != rawN.levels.size() ||
        mr.levels.size() != rawMR.levels.size())
        throw std::runtime_error("Texture storage changed");
    for (std::size_t l = 0; l < chain.size(); ++l) {
        const auto n = be::texturePixels(normal, l);
        const auto m = be::texturePixels(mr, l);
        if (n.size() != chain[l].pixels.size() * 4 || n.size() != m.size())
            throw std::runtime_error("Wrong decoded size");
        for (std::size_t i = 0; i < chain[l].pixels.size(); ++i) {
            const auto p = chain[l].pixels[i];
            auto near = [](int a, int b) { return std::abs(a - b) <= 3; };
            if (!near(n[4 * i], unorm(.5f * p.x + .5f)) ||
                !near(n[4 * i + 1], unorm(.5f * p.y + .5f)) || !near(m[4 * i], occlusion) ||
                !near(m[4 * i + 1], unorm(p.roughness)) || !near(m[4 * i + 2], metal) ||
                !near(m[4 * i + 3], 255))
                throw std::runtime_error("Decoded channel outside the expected range");
        }
    }
    const auto last = chain.size() - 1;
    const auto before = be::texturePixels(rawMR, last).at(1);
    const auto after = be::texturePixels(mr, last).at(1);
    if (after <= before)
        throw std::runtime_error("Fitted roughness was lost in BC7");
    std::cout << w << 'x' << h << "  " << chain.size() << " levels  BC5 + BC7: " << stock << " -> "
              << bytes << " bytes  last roughness: " << int(before) << " -> " << int(after) << "/255\n";
}
} // namespace
int main() try {
    compare(32, 32);
    compare(17, 9);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
