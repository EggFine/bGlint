#pragma once

#include <glintbake/dual.hpp>

#include <functional>
#ifndef GLINTBAKE_MEMORY_ONLY
#include <filesystem>
#endif

namespace glintbake::cli {
using Sink = std::function<void(std::span<const unsigned char>)>;
struct SingleView {
    const Level& base;
    std::span<const Level> mips;
};
void emit_ktx2(const Sink& sink, SingleView levels);
void emit_ktx2(const Sink& sink, std::span<const Level> levels);
void emit_ktx2(const Sink& sink, const DualChain& chain);
#ifndef GLINTBAKE_MEMORY_ONLY
// RGBA8 UNORM, linear. RGB = normal remapped to [0,1], A = roughness.
void write_ktx2(const std::filesystem::path& path, SingleView levels);
void write_ktx2(const std::filesystem::path& path, std::span<const Level> levels);
// Two RGBA8 array layers. Both contain remapped XY, roughness and weight.
void write_ktx2(const std::filesystem::path& path, const DualChain& chain);
#endif
} // namespace glintbake::cli
