#pragma once
#include <bglint/directional.hpp>
#include <optional>

namespace bglint {
// Both layouts use linear UNORM. BC7 stores normal RGB, roughness A. In the
// pair, BC5 stores XY and the separate BC7 repeats roughness across RGBA.
enum class Layout { bc7, bc5_bc7 };
using Block = std::array<std::uint8_t, 16>;
struct BlockLevel {
    std::uint32_t width, height;
    std::vector<Block> primary, roughness; // row-major 4x4 blocks, edge replicated
};
struct CompressionOptions {
    Layout layout = Layout::bc5_bc7;
    unsigned threads = 0;
    std::optional<Method> method; // empty = choose after encoding and decoding
    bool feedback = false;        // automatic only, try a second encode on lower levels
    bool perceptual = false;      // score neighboring decoded blocks, LOD transitions and motion
};
struct CompressedChain {
    Layout layout;
    std::vector<BlockLevel> levels;
    Choice selected;
    // Only present during automatic selection. All scores refer to decoded data.
    std::optional<Assessment> assessment;
    Choice beforeCompression;
    bool attemptedFeedback = false, usedFeedback = false;
    ProbeScore beforeFeedback{};
    // Angle layouts use XY in BC5 and ZW in RG of the companion BC7.
    // selected then identifies the peak source, not the decoder.
    std::optional<DirectionalLayout> angles;
    std::size_t optimizedBlocks = 0, appliedBlocks = 0;
    double initialLoss = 0, finalLoss = 0;
    bool perceptual = false;
};
[[nodiscard]] CompressedChain bakeCompressed(std::span<const Texel> input, std::uint32_t width,
                                             std::uint32_t height, CompressionOptions options = {});
// Encode either angular method. A second candidate is tested after decoding.
[[nodiscard]] CompressedChain compressAngles(const DirectionalChain& input, Layout layout,
                                             unsigned threads = 0);
[[nodiscard]] std::vector<RGBA8> decodeAngleBlocks(const BlockLevel& level, Layout layout);
// Decode blocks produced by this encoder for inspection. Paired results store
// (X,Y,0,roughness). Reconstruct Z *after* filtering XY. Supports BC7 mode 6.
[[nodiscard]] std::vector<RGBA8> decodeBlocks(const BlockLevel& level, Layout layout);
} // namespace bglint
