#pragma once

#include <glintbake/bake.hpp>

#include <filesystem>

namespace glintbake::cli {
// RGBA8 UNORM, linear. RGB = normal remapped to [0,1], A = roughness.
void write_ktx2(const std::filesystem::path& path, std::span<const Level> levels);
} // namespace glintbake::cli
