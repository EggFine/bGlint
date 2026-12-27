// Test driver for one glTF material with two textures. Runs one import per process.
#include "ktx2.hpp"
#include <Assets/Gltf.hpp>
#include <glintbake/bengine.hpp>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <stdexcept>
#ifdef __linux__
#include <fstream>
#endif

std::optional<glintbake::bengine::Settings> testBakeOptions;

namespace {
void exportLevels(const be::Texture& n, const be::Texture& m, const char* path) {
    std::vector<glintbake::Level> levels;
    unsigned w = n.width, h = n.height;
    if (w != m.width || h != m.height || n.levels.size() != m.levels.size() || n.levels.empty())
        throw std::runtime_error("Incompatible compressed maps");
    for (std::size_t l = 0; l < n.levels.size(); ++l) {
        const auto xy = be::texturePixels(n, l), mr = be::texturePixels(m, l);
        auto& level = levels.emplace_back(w, h, std::vector<glintbake::Texel>{});
        level.pixels.reserve(std::size_t(w) * h);
        for (std::size_t i = 0; i < xy.size(); i += 4) {
            const float x = xy[i] / 127.5f - 1, y = xy[i + 1] / 127.5f - 1;
            const float z = std::sqrt(std::max(0.f, 1 - x * x - y * y));
            level.pixels.push_back({x, y, z, mr[i + 1] / 255.f});
        }
        w = std::max(w / 2, 1u);
        h = std::max(h / 2, 1u);
    }
    glintbake::cli::write_ktx2(path, levels);
}
} // namespace

int main(int argc, char** argv) try {
    if (argc != 4 && argc != 5)
        throw std::invalid_argument(
            "Expected model.gltf cache-dir|- stock|vmf|fit|auto [decoded.ktx2]");
    const std::string mode = argv[3];
    if (mode == "fit" || mode == "vmf")
        testBakeOptions = {
            mode == "fit" ? glintbake::bengine::Mode::fit : glintbake::bengine::Mode::vmf, 4};
    else if (mode == "auto")
        testBakeOptions = {glintbake::bengine::Mode::automatic, 4};
    else if (mode != "stock")
        throw std::invalid_argument("Unknown method");
    if (std::string_view(argv[2]) != "-")
        be::setTextureCache(argv[2]);
    std::size_t progress = 0;
    const auto start = std::chrono::steady_clock::now();
    auto scene = be::loadGltf(argv[1], [&](std::size_t count, std::size_t total) {
        if (count != ++progress || count > total)
            throw std::runtime_error("Bad progress sequence");
    });
    const auto elapsed =
        std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start);
    long peakKiB = 0;
#ifdef __linux__
    std::ifstream status("/proc/self/status");
    for (std::string line; std::getline(status, line);)
        if (line.starts_with("VmHWM:"))
            peakKiB = std::stol(line.substr(6));
#endif
    auto& mesh = scene.mesh;
    const auto& mat = mesh.materials.at(0);
    const auto& n = mesh.textures.at(mat.textures[2]);
    const auto& m = mesh.textures.at(mat.textures[1]);
    const auto stats = be::cookStats();
    if (progress != mesh.textures.size() || mesh.parts.empty() || n.name.empty() || m.name.empty())
        throw std::runtime_error("Missing texture or draw");
    const auto bytes = be::textureBytes(n) + be::textureBytes(m);
    if (!be::textureCache().empty()) {
        if (n.format != be::TextureFormat::BC5 || m.format != be::TextureFormat::BC7 || !n.cooked ||
            !m.cooked || be::releaseTextures(mesh) < bytes)
            throw std::runtime_error("Expected releasable BC5 and BC7");
        be::restoreTextures(mesh);
        if (n.released() || m.released() || bytes != be::textureBytes(n) + be::textureBytes(m))
            throw std::runtime_error("Texture restore failed");
        if (argc == 5)
            exportLevels(n, m, argv[4]);
    } else if (n.rgba.empty() || m.rgba.empty() || n.cooked || m.cooked) {
        throw std::runtime_error("Cooking should be off");
    }
    std::cout << stats.cooked << ' ' << stats.cached << ' ' << n.cooked << ' ' << m.cooked << ' '
              << bytes << ' ' << elapsed.count() << ' ' << peakKiB << '\n';
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
