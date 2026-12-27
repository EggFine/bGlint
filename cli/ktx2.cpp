#include "ktx2.hpp"

#include <algorithm>
#include <array>
#ifndef GLINTBAKE_MEMORY_ONLY
#include <fstream>
#endif
#include <stdexcept>
#include <string>

namespace glintbake::cli {
namespace {
using Bytes = std::vector<unsigned char>;
void u32(Bytes& out, std::uint32_t v) {
    for (int i = 0; i < 4; ++i)
        out.push_back(static_cast<unsigned char>(v >> (i * 8)));
}
void u64(Bytes& out, std::uint64_t v) {
    u32(out, std::uint32_t(v));
    u32(out, std::uint32_t(v >> 32));
}

// KTX 2.0 basic data format descriptor, one linear RGBSDA block per texel.
// Keep the serializer deliberately restricted to VK_FORMAT_R8G8B8A8_UNORM.
Bytes descriptor() {
    Bytes d;
    u32(d, 92);
    u32(d, 0);
    u32(d, 2 | (88u << 16)); // size, Khronos basic, version + block size
    u32(d, 1 | (1u << 16));  // RGBSDA, unspecified primaries, linear, straight alpha
    u32(d, 0);
    u32(d, 4);
    u32(d, 0); // 1x1x1x1, 4 bytes in plane 0
    for (unsigned c = 0; c < 4; ++c) {
        const unsigned channel = c == 3 ? 15 : c;
        u32(d, c * 8 | (7u << 16) | (channel << 24));
        u32(d, 0);
        u32(d, 0);
        u32(d, 255); // sample position and UNORM range
    }
    return d;
}

struct Size {
    unsigned width, height;
    std::uint64_t bytes(unsigned layers) const { return std::uint64_t(width) * height * 4 * layers; }
};

Bytes header(std::span<const Size> levels, unsigned layers) {
    Bytes out{0xab, 0x4b, 0x54, 0x58, 0x20, 0x32, 0x30, 0xbb, 0x0d, 0x0a, 0x1a, 0x0a};
    const auto count = std::uint32_t(levels.size());
    const Bytes dfd = descriptor();
    std::string writer = std::string("KTXwriter") + '\0' + "GlintBake " GLINTBAKE_VERSION;
    Bytes metadata;
    if (layers == 2)
        writer += " (dual-xy-r-weight-v1)";
    u32(metadata, std::uint32_t(writer.size() + 1));
    metadata.insert(metadata.end(), writer.begin(), writer.end());
    metadata.push_back(0);
    while (metadata.size() % 4)
        metadata.push_back(0);
    const std::uint32_t dfdStart = 80 + 24 * count, kvStart = dfdStart + std::uint32_t(dfd.size());
    u32(out, 37);
    u32(out, 1);
    u32(out, levels.front().width);
    u32(out, levels.front().height);
    u32(out, 0);
    u32(out, layers == 1 ? 0 : layers);
    u32(out, 1);
    u32(out, count);
    u32(out, 0);
    u32(out, dfdStart);
    u32(out, std::uint32_t(dfd.size()));
    u32(out, kvStart);
    u32(out, std::uint32_t(metadata.size()));
    u64(out, 0);
    u64(out, 0);

    // Index from largest to smallest, payloads in reverse order.
    std::uint64_t end = kvStart + metadata.size();
    for (const auto& level : levels)
        end += level.bytes(layers);
    for (const auto& level : levels) {
        const auto size = level.bytes(layers);
        end -= size;
        u64(out, end);
        u64(out, size);
        u64(out, size);
    }
    out.insert(out.end(), dfd.begin(), dfd.end());
    out.insert(out.end(), metadata.begin(), metadata.end());
    return out;
}

template <class Get>
void write(const Sink& sink, std::span<const Size> levels, unsigned layers, Get pixel) {
    const auto prefix = header(levels, layers);
    sink(prefix);
    for (std::size_t lod = levels.size(); lod-- > 0;) {
        const auto [w, h] = levels[lod];
        Bytes row(std::size_t(w) * 4);
        for (unsigned layer = 0; layer < layers; ++layer)
            for (unsigned y = 0; y < h; ++y) {
                for (unsigned x = 0; x < w; ++x) {
                    const auto value = pixel(lod, std::size_t(y) * w + x, layer);
                    std::copy(value.begin(), value.end(), &row[std::size_t(x) * 4]);
                }
                sink(row);
            }
    }
}

#ifndef GLINTBAKE_MEMORY_ONLY
template <class Levels> void toFile(const std::filesystem::path& path, const Levels& levels) {
    std::ofstream file;
    file.exceptions(std::ios::failbit | std::ios::badbit);
    file.open(path, std::ios::binary | std::ios::out | std::ios::noreplace);
    try {
        emit_ktx2(
            [&](std::span<const unsigned char> data) {
                file.write(reinterpret_cast<const char*>(data.data()), std::streamsize(data.size()));
            },
            levels);
        file.close();
    } catch (...) {
        file.exceptions(std::ios::goodbit);
        file.close();
        std::error_code ignored;
        std::filesystem::remove(path, ignored);
        throw;
    }
}

#endif
} // namespace

void emit_ktx2(const Sink& sink, std::span<const Level> levels) {
    if (levels.empty())
        throw std::invalid_argument("Missing base level");
    emit_ktx2(sink, SingleView{levels.front(), levels.subspan(1)});
}

void emit_ktx2(const Sink& sink, SingleView levels) {
    std::vector<Size> sizes{{levels.base.width, levels.base.height}};
    for (const auto& l : levels.mips)
        sizes.push_back({l.width, l.height});
    write(sink, sizes, 1, [&](std::size_t lod, std::size_t i, unsigned) {
        const auto& level = lod ? levels.mips[lod - 1] : levels.base;
        return packSingle(level.pixels[i]);
    });
}

void emit_ktx2(const Sink& sink, const DualChain& chain) {
    std::vector<Size> sizes{{chain.base.width, chain.base.height}};
    for (const auto& l : chain.mips)
        sizes.push_back({l.width, l.height});
    write(sink, sizes, 2, [&](std::size_t lod, std::size_t i, unsigned layer) {
        if (lod)
            return packDual(chain.mips[lod - 1].pixels[i])[layer];
        const auto p = chain.base.pixels[i];
        return packDual({p, p})[layer];
    });
}
#ifndef GLINTBAKE_MEMORY_ONLY
void write_ktx2(const std::filesystem::path& path, std::span<const Level> levels) {
    toFile(path, levels);
}
void write_ktx2(const std::filesystem::path& path, SingleView levels) {
    toFile(path, levels);
}
void write_ktx2(const std::filesystem::path& path, const DualChain& chain) {
    toFile(path, chain);
}
#endif
} // namespace glintbake::cli
