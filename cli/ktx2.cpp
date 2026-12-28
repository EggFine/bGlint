#include "ktx2.hpp"

#include <algorithm>
#include <array>
#ifndef BGLINT_MEMORY_ONLY
#include <fstream>
#endif
#include <stdexcept>
#include <string>
#include <string_view>

namespace bglint::cli {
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
Bytes descriptor(unsigned format) {
    if (format == 141 || format == 145) {
        // Khronos basic data format descriptor. BC5 has two independent
        // 64-bit channel samples. BC7 has one 128-bit color sample.
        const bool xy = format == 141;
        Bytes d;
        const unsigned size = xy ? 60 : 44;
        u32(d, size);
        u32(d, 0);
        u32(d, 2 | ((size - 4) << 16));
        u32(d, (xy ? 132 : 134) | (1u << 16)); // unspecified primaries, linear UNORM
        u32(d, 0x303);
        u32(d, 16);
        u32(d, 0);
        for (unsigned channel = 0; channel < (xy ? 2u : 1u); ++channel) {
            u32(d, channel * 64 | ((xy ? 63u : 127u) << 16) | (channel << 24));
            u32(d, 0);
            u32(d, 0);
            u32(d, 0xffffffffu);
        }
        return d;
    }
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
    std::uint64_t bytes(unsigned layers, unsigned format) const {
        if (format == 37)
            return std::uint64_t(width) * height * 4 * layers;
        return ((std::uint64_t(width) + 3) / 4) * ((std::uint64_t(height) + 3) / 4) * 16;
    }
};

Bytes header(std::span<const Size> levels, unsigned layers, unsigned format = 37,
             std::string_view tag = {}) {
    Bytes out{0xab, 0x4b, 0x54, 0x58, 0x20, 0x32, 0x30, 0xbb, 0x0d, 0x0a, 0x1a, 0x0a};
    const auto count = std::uint32_t(levels.size());
    const Bytes dfd = descriptor(format);
    std::string writer = std::string("KTXwriter") + '\0' + "bGlint " BGLINT_VERSION;
    Bytes metadata;
    if (layers == 2 && tag.empty())
        writer += " (dual-xy-r-weight-v1)";
    if (!tag.empty())
        writer += " (" + std::string(tag) + ")";
    u32(metadata, std::uint32_t(writer.size() + 1));
    metadata.insert(metadata.end(), writer.begin(), writer.end());
    metadata.push_back(0);
    while (metadata.size() % 4)
        metadata.push_back(0);
    const std::uint32_t dfdStart = 80 + 24 * count, kvStart = dfdStart + std::uint32_t(dfd.size());
    u32(out, format);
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
    const unsigned padding = format == 37 ? 0 : unsigned((16 - end % 16) % 16);
    end += padding;
    for (const auto& level : levels)
        end += level.bytes(layers, format);
    for (const auto& level : levels) {
        const auto size = level.bytes(layers, format);
        end -= size;
        u64(out, end);
        u64(out, size);
        u64(out, size);
    }
    out.insert(out.end(), dfd.begin(), dfd.end());
    out.insert(out.end(), metadata.begin(), metadata.end());
    out.insert(out.end(), padding, 0);
    return out;
}

template <class Get>
void write(const Sink& sink, std::span<const Size> levels, unsigned layers, Get pixel,
           std::string_view tag = {}) {
    const auto prefix = header(levels, layers, 37, tag);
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

#ifndef BGLINT_MEMORY_ONLY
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

void emit_ktx2(const Sink& sink, BlockView view) {
    const auto& levels = view.chain.levels;
    const bool pair = view.chain.layout == Layout::bc5_bc7;
    if (levels.empty() || (!pair && view.roughness))
        throw std::invalid_argument("Missing block plane");
    std::vector<Size> sizes;
    const unsigned format = pair && !view.roughness ? 141 : 145;
    const auto plane = [&](const BlockLevel& l) -> const auto& {
        return view.roughness ? l.roughness : l.primary;
    };
    for (const auto& l : levels) {
        sizes.push_back({l.width, l.height});
        if (sizes.back().bytes(1, format) != plane(l).size() * 16)
            throw std::invalid_argument("Wrong block count");
    }
    std::string tag;
    if (view.chain.angles) {
        tag = *view.chain.angles == DirectionalLayout::radial ? "radial" : "directional";
        tag += !pair ? "-bc7-v1" : view.roughness ? "-zw-bc7-v1" : "-xy-bc5-v1";
    }
    sink(header(sizes, 1, format, tag));
    static_assert(sizeof(Block) == 16);
    for (std::size_t lod = levels.size(); lod-- > 0;) {
        const auto& v = plane(levels[lod]);
        sink({reinterpret_cast<const unsigned char*>(v.data()), v.size() * 16});
    }
}

void emit_ktx2(const Sink& sink, std::span<const Level> levels) {
    if (levels.empty())
        throw std::invalid_argument("Missing base level");
    emit_ktx2(sink, SingleView{levels.front(), levels.subspan(1)});
}

void emit_ktx2(const Sink& sink, SingleView levels) {
    std::vector<Size> sizes{{levels.base.width, levels.base.height}};
    for (const auto& l : levels.mips)
        sizes.push_back({l.width, l.height});
    write(
        sink, sizes, 1,
        [&](std::size_t lod, std::size_t i, unsigned) {
            const auto& level = lod ? levels.mips[lod - 1] : levels.base;
            return packSingle(level.pixels[i]);
        },
        levels.clamp ? "clamp-xyz-r-v1" : "");
}

void emit_ktx2(const Sink& sink, const DirectionalChain& chain) {
    if (chain.levels.empty())
        throw std::invalid_argument("Missing directional base");
    std::vector<Size> sizes;
    for (const auto& level : chain.levels) {
        if (!level.width || !level.height ||
            std::uint64_t(level.width) * level.height != level.pixels.size())
            throw std::invalid_argument("Invalid directional level");
        sizes.push_back({level.width, level.height});
    }
    write(
        sink, sizes, 1,
        [&](std::size_t lod, std::size_t i, unsigned) { return chain.levels[lod].pixels[i]; },
        chain.layout == DirectionalLayout::radial ? "radial-xyz-peak-v1"
                                                  : "directional-xy-tail-peak-v1");
}

void emit_ktx2(const Sink& sink, const AnisotropicChain& chain) {
    if (chain.empty())
        throw std::invalid_argument("Missing anisotropic data");
    std::vector<Size> sizes;
    for (const auto& l : chain) {
        if (!l.width || !l.height || std::uint64_t(l.width) * l.height != l.pixels.size())
            throw std::invalid_argument("Invalid anisotropic level");
        sizes.push_back({l.width, l.height});
    }
    write(
        sink, sizes, 2,
        [&](std::size_t lod, std::size_t i, unsigned layer) {
            const auto& p = chain[lod].pixels[i];
            return layer ? p.stretch : p.material;
        },
        "ellipse-xyz-r-q-v1");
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
#ifndef BGLINT_MEMORY_ONLY
void write_ktx2(const std::filesystem::path& path, std::span<const Level> levels) {
    toFile(path, levels);
}
void write_ktx2(const std::filesystem::path& path, BlockView view) {
    toFile(path, view);
}
void write_ktx2(const std::filesystem::path& path, SingleView levels) {
    toFile(path, levels);
}
void write_ktx2(const std::filesystem::path& path, const DirectionalChain& chain) {
    toFile(path, chain);
}
void write_ktx2(const std::filesystem::path& path, const AnisotropicChain& chain) {
    toFile(path, chain);
}
void write_ktx2(const std::filesystem::path& path, const DualChain& chain) {
    toFile(path, chain);
}
#endif
} // namespace bglint::cli
