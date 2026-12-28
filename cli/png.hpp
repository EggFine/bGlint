#pragma once
#include <bglint/bake.hpp>
#include <cstddef>

namespace bglint::cli {
std::vector<std::uint16_t> decodeIslands(std::span<const unsigned char> bytes, unsigned& width,
                                         unsigned& height);
Level decode(std::span<const unsigned char> normal, std::span<const unsigned char> roughness,
             unsigned channel, bool flip, std::size_t maxPixels = 8192ull * 8192,
             std::span<const std::uint16_t> labels = {});
} // namespace bglint::cli
