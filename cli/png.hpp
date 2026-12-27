#pragma once
#include <cstddef>
#include <glintbake/bake.hpp>

namespace glintbake::cli {
Level decode(std::span<const unsigned char> normal, std::span<const unsigned char> roughness,
             unsigned channel, bool flip, std::size_t maxPixels = 8192ull * 8192);
}
