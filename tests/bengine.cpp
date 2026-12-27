#include <Assets/TextureCook.hpp>
#include <glintbake/bengine.hpp>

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
    const auto pair = glintbake::bengine::encodePair(rawN, rawMR);
    const auto& normal = pair.normal;
    const auto& mr = pair.metalRough;
    const auto sourceN = rawN, sourceMR = rawMR;
    const float nPsnr = be::cookTexture(rawN, be::TextureUse::Normal);
    const float mPsnr = be::cookTexture(rawMR, be::TextureUse::Data);
    if (normal.levels[0] != rawN.levels[0] || mr.levels[0] != rawMR.levels[0] ||
        nPsnr != pair.normalPsnr || mPsnr != pair.metalRoughPsnr)
        throw std::runtime_error("Base blocks or PSNR changed");
    const auto chain = glintbake::bake(samples, w, h);
    using namespace glintbake::bengine;
    const auto chosen = encodePair(sourceN, sourceMR, {Mode::automatic, 2});
    const auto other = encodePair(sourceN, sourceMR, {Mode::vmf, 1});
    const be::Texture& expectedN =
        chosen.choice == Choice::fit ? normal : (chosen.choice == Choice::vmf ? other.normal : rawN);
    const be::Texture& expectedMR =
        chosen.choice == Choice::fit ? mr : (chosen.choice == Choice::vmf ? other.metalRough : rawMR);
    if (chosen.normal.levels != expectedN.levels || chosen.metalRough.levels != expectedMR.levels)
        throw std::runtime_error("Auto mixed two different pairs");
    if (h < 12 && chosen.choice != Choice::stock)
        throw std::runtime_error("Tiny textures should keep the stock chain");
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
void packed() {
    be::Texture n, m;
    n.width = m.width = 16;
    n.height = m.height = 16;
    for (int i = 0; i < 256; ++i) {
        const auto k = std::uint8_t(i);
        n.rgba.insert(n.rgba.end(), {128, 128, 255, 255});
        m.rgba.insert(m.rgba.end(),
                      {k, 128, std::uint8_t(255 - k), std::uint8_t(k % 3 == 0 ? 64 : 255)});
    }
    const auto result = glintbake::bengine::encodePair(n, m);
    auto original = m;
    be::cookTexture(m, be::TextureUse::Data);
    if (result.metalRough.levels != m.levels)
        throw std::runtime_error("Non-roughness channels have changed");
    n.rgba.at(2) = 5;
    try {
        (void)glintbake::bengine::encodePair(n, original);
        throw std::runtime_error("Negative Z accepted");
    } catch (const std::invalid_argument&) {
    }
}

void planner() {
    using namespace glintbake::bengine;
    be::Mesh mesh;
    mesh.materials.emplace_back().textures = {-1, 1, 0, -1, -1};
    mesh.textures.resize(2);
    int reads = 0;
    auto read = [&](std::size_t i) {
        ++reads;
        return Bytes{std::uint8_t(i)};
    };
    auto decode = [](const Bytes& b, be::Texture& t) {
        t.width = 8;
        t.height = 8 + b.at(0);
        t.rgba.assign(4 * t.width * t.height, 255);
    };
    cookPairs(mesh, read, decode);
    if (reads)
        throw std::runtime_error("Unexpected source access with the cache off");
    be::setTextureCache(std::filesystem::current_path());
    const auto skipped = cookPairs(mesh, read, decode);
    if (reads != 2 || skipped.baked || skipped.cached || mesh.textures[0].width ||
        mesh.textures[1].width)
        throw std::runtime_error("Mismatched dimensions must leave both placeholders untouched");
    try {
        cookPairs(mesh, read, [&](const Bytes& b, be::Texture& dst) {
            if (b[0])
                throw std::invalid_argument("missing second texture");
            decode(b, dst);
        });
        throw std::runtime_error("Decoder error swallowed");
    } catch (const std::invalid_argument&) {
    }
    if (!mesh.textures[0].rgba.empty() || !mesh.textures[1].rgba.empty())
        throw std::runtime_error("Decoder error partially changed the mesh");
    be::setTextureCache({});
}
} // namespace
int main() try {
    compare(32, 32);
    compare(17, 9);
    packed();
    planner();
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
