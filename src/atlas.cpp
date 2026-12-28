#include "internal.hpp"
#include <bglint/atlas.hpp>

namespace bglint {
namespace {
using namespace detail;
using Id = std::uint16_t;
struct Region {
    const Footprint& box;
    std::span<const Id> ids;
    double coverage;
    double area() const { return coverage; }
    template <class Visit> void visit(Visit f) const {
        for (auto y = box.ys.begin(); y < box.ys.end(); ++y)
            for (auto x = box.xs.begin(); x < box.xs.end(); ++x) {
                auto i = y * box.src.width + x;
                if (ids[i])
                    f(box.src.pixels[i], double(box.ys.weight(y) * box.xs.weight(x)));
            }
    }
};

// Each pass propagates one ring. A contested texel means two required
// gutters overlap. Resolve ties *within* one chart by row-major order.
bool pad(Level& level, std::vector<Id>& labels, unsigned radius) {
    const auto w = level.width, h = level.height;
    if (!radius)
        return true;
    auto next = labels;
    for (unsigned pass = 0; pass < radius; ++pass) {
        bool changed = false;
        for (unsigned y = 0; y < h; ++y)
            for (unsigned x = 0; x < w; ++x) {
                const auto i = std::size_t(y) * w + x;
                for (unsigned j = y ? y - 1 : 0; j <= std::min(y + 1, h - 1); ++j)
                    for (unsigned k = x ? x - 1 : 0; k <= std::min(x + 1, w - 1); ++k) {
                        const auto n = std::size_t(j) * w + k;
                        if (!labels[n])
                            continue;
                        if (next[i] && next[i] != labels[n])
                            return false;
                        if (next[i])
                            continue;
                        level.pixels[i] = level.pixels[n];
                        next[i] = labels[n];
                        changed = true;
                    }
            }
        if (!changed)
            break;
        labels = next;
    }
    return true;
}
} // namespace
unsigned atlasPadding(unsigned taps) {
    if (!taps || taps > 16)
        throw std::invalid_argument("Atlas tap count must be in [1,16]");
    return (taps + 1) / 2;
}
AtlasChain bakeAtlas(std::span<const Texel> pixels, std::span<const Id> labels, std::uint32_t width,
                     std::uint32_t height, AtlasOptions options) {
    if (!width || !height || std::uint64_t(width) * height != pixels.size() ||
        labels.size() != pixels.size() ||
        std::none_of(labels.begin(), labels.end(), [](Id id) { return id != 0; }))
        throw std::invalid_argument("Expected aligned nonempty labels and material");
    if (options.method != Method::fit && options.method != Method::vmf && options.method != Method::box)
        throw std::invalid_argument("Atlas supports fit, vmf and box");
    if (options.padding > 32)
        throw std::invalid_argument("Atlas padding must be in [0,32]");
    AtlasChain out;
    out.levels.reserve(std::bit_width(std::max(width, height)));
    {
        std::vector<Texel> valid(pixels.begin(), pixels.end());
        for (std::size_t i = 0; i < valid.size(); ++i)
            if (!labels[i])
                valid[i] = {};
        out.levels.push_back(normalized(valid, width, height));
    }
    std::vector<Id> ids(labels.begin(), labels.end());
    if (!pad(out.levels.front(), ids, options.padding))
        throw std::invalid_argument("UV islands overlap at the requested base padding");
    while (width > 1 || height > 1) {
        width = std::max(width / 2, 1u);
        height = std::max(height / 2, 1u);
        Level level{width, height, std::vector<Texel>(std::size_t(width) * height)};
        ids.assign(level.pixels.size(), 0);
        std::atomic<bool> mixed = false;
        reduce(out.levels.front(), std::span(&level, 1), options.threads,
               [&](const Footprint& box, std::size_t, std::size_t index) -> Texel {
                   Id id = 0;
                   double area = 0;
                   for (auto y = box.ys.begin(); y < box.ys.end(); ++y)
                       for (auto x = box.xs.begin(); x < box.xs.end(); ++x) {
                           const auto label = labels[y * box.src.width + x];
                           if (!label)
                               continue;
                           if (id && label != id) {
                               mixed.store(true);
                               return {};
                           }
                           id = label;
                           area += double(box.ys.weight(y) * box.xs.weight(x));
                       }
                   ids[index] = id;
                   if (!id)
                       return {};
                   return filter(Region{box, labels, area}, options.method);
               });
        if (mixed.load()) {
            out.stop = AtlasStop::mixedFootprint;
            break;
        }
        if (!pad(level, ids, options.padding)) {
            out.stop = AtlasStop::overlappingPadding;
            break;
        }
        out.levels.push_back(std::move(level));
    }
    return out;
}
} // namespace bglint
