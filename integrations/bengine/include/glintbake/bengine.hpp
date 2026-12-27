#pragma once

#include <Assets/TextureCook.hpp>
#include <glintbake/bake.hpp>

#include <cstddef>
#include <functional>
#include <utility>

namespace glintbake::bengine {

enum class Mode { fit, vmf, automatic };
enum class Choice { stock, vmf, fit };

struct Settings {
    Mode mode = Mode::fit;
    unsigned threads = 0; // Applies only to GlintBake. BC encoding uses bEngine's worker pool.
};

struct Pair {
    be::Texture normal, metalRough;
    float normalPsnr{}, metalRoughPsnr{};
    Choice choice = Choice::stock;
};

// Input is linear RGBA8, with tangent normal RGB and perceptual roughness in G.
// The caller is responsible for matching UVs when using this lower-level API.
[[nodiscard]] Pair encodePair(const be::Texture& normal, const be::Texture& metalRough,
                              Settings settings = {});

using Bytes = std::vector<std::uint8_t>;
using Read = std::function<Bytes(std::size_t textureIndex)>;
using Decode = std::function<void(const Bytes&, be::Texture&)>;
struct Stats {
    std::size_t baked{}, cached{}; // pairs, not individual textures
};

// Call on a static mesh with all material references and texture placeholders
// populated, before the engine's per-texture jobs. Leave RGBA8 jobs to bEngine.
// The same encoded bytes must always decode to the same pixels.
Stats cookPairs(be::Mesh& mesh, const Read& read, const Decode& decode, Settings settings = {});

} // namespace glintbake::bengine
