#pragma once
#include <bglint/adaptive.hpp>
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
};
[[nodiscard]] CompressedChain bakeCompressed(std::span<const Texel> input, std::uint32_t width,
                                             std::uint32_t height, CompressionOptions options = {});
// Decode blocks produced by this encoder for inspection. Paired results store
// (X,Y,0,roughness). Reconstruct Z *after* filtering XY. Supports BC7 mode 6.
[[nodiscard]] std::vector<RGBA8> decodeBlocks(const BlockLevel& level, Layout layout);
} // namespace bglint
