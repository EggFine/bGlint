#pragma once
#include <bglint/compress.hpp>
namespace bglint::detail {
using Tile = std::array<RGBA8, 16>;
Block encodeBC7(const Tile& pixels);
Block encodeBC5(const Tile& pixels);
Tile decodeBC7(const Block& bits);
void decodeBC5(const Block& bits, Tile& pixels);
} // namespace bglint::detail
