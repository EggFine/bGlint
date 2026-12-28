#pragma once

#include <bglint/anisotropic.hpp>
#include <bglint/compress.hpp>
#include <bglint/directional.hpp>

#include <functional>
#ifndef BGLINT_MEMORY_ONLY
#include <filesystem>
#endif

namespace bglint::cli {
using Sink = std::function<void(std::span<const unsigned char>)>;
struct BlockView {
    const CompressedChain& chain;
    bool roughness = false;
};
void emit_ktx2(const Sink& sink, BlockView view);
void emit_ktx2(const Sink& sink, const DirectionalChain& chain);
struct SingleView {
    const Level& base;
    std::span<const Level> mips;
    bool clamp = false;
};
void emit_ktx2(const Sink& sink, SingleView levels);
void emit_ktx2(const Sink& sink, std::span<const Level> levels);
void emit_ktx2(const Sink& sink, const AnisotropicChain& chain);
void emit_ktx2(const Sink& sink, const DualChain& chain);
#ifndef BGLINT_MEMORY_ONLY
void write_ktx2(const std::filesystem::path& path, BlockView view);
void write_ktx2(const std::filesystem::path& path, const DirectionalChain& chain);
// RGBA8 UNORM, linear. RGB = normal remapped to [0,1], A = roughness.
void write_ktx2(const std::filesystem::path& path, SingleView levels);
void write_ktx2(const std::filesystem::path& path, std::span<const Level> levels);
// Two RGBA8 array layers. Both contain remapped XY, roughness and weight.
void write_ktx2(const std::filesystem::path& path, const AnisotropicChain& chain);
void write_ktx2(const std::filesystem::path& path, const DualChain& chain);
#endif
} // namespace bglint::cli
