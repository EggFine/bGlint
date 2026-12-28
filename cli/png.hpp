#pragma once
#include <cstddef>
#include <bglint/bake.hpp>

namespace bglint::cli {
Level decode(std::span<const unsigned char> normal, std::span<const unsigned char> roughness,
             unsigned channel, bool flip, std::size_t maxPixels = 8192ull * 8192);
}
