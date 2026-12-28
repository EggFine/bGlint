#include "blocks.hpp"
#include "probe.hpp"
#include <utility>

namespace bglint {
namespace {
using namespace detail;
constexpr std::size_t groups(unsigned n) {
    return n / 4 + (n % 4 != 0);
}
void check(Layout layout) {
    if (layout != Layout::bc7 && layout != Layout::bc5_bc7)
        throw std::invalid_argument("Unknown block layout");
}
template <class F> void parallel(std::size_t total, unsigned requested, F process) {
#ifndef BGLINT_SERIAL
    const unsigned lanes =
        std::clamp(requested ? requested : std::thread::hardware_concurrency(), 1u, 64u);
    if (total >= 1024 && lanes > 1) {
        std::atomic<std::size_t> next = 0;
        auto work = [&] {
            for (;;) {
                const auto begin = next.fetch_add(64, std::memory_order_relaxed);
                if (begin >= total)
                    break;
                for (auto i = begin; i < std::min(begin + 64, total); ++i)
                    process(i);
            }
        };
        std::vector<std::jthread> pool;
        for (unsigned i = 1; i < lanes; ++i)
            pool.emplace_back(work);
        work();
        return;
    }
#else
    (void)requested;
#endif
    for (std::size_t i = 0; i < total; ++i)
        process(i);
}

// Optional error feedback pushes lower-level inputs away from the decoded
// error, then re-fits the *whole* block, including indices and shared p-bits.
BlockLevel encode(const Level& level, Layout layout, unsigned threads,
                  std::span<const RGBA8> previous = {}) {
    const auto w = level.width, h = level.height;
    const auto stride = groups(w), count = stride * groups(h);
    BlockLevel output{w, h, std::vector<Block>(count), {}};
    const bool pair = layout == Layout::bc5_bc7;
    if (pair)
        output.roughness.resize(count);
    parallel(count, threads, [&](std::size_t i) {
        Tile p{};
        for (unsigned t = 0; t < 16; ++t) {
            const auto x = std::min<std::size_t>(w - 1, (i % stride) * 4 + t % 4);
            const auto y = std::min<std::size_t>(h - 1, (i / stride) * 4 + t / 4);
            const auto k = y * w + x;
            p[t] = packSingle(level.pixels[k]);
            if (!previous.empty()) {
                for (unsigned c = 0; c < 4; ++c) {
                    if (c == 2 && pair)
                        continue;
                    const int a = p[t][c];
                    const int d = std::clamp(a - previous[k][c], -12, 12);
                    p[t][c] = std::uint8_t(std::clamp(a + d / 2, 0, 255));
                }
            }
        }
        if (pair) {
            output.primary[i] = encodeBC5(p);
            for (auto& pixel : p)
                pixel.fill(pixel[3]);
            output.roughness[i] = encodeBC7(p);
        } else
            output.primary[i] = encodeBC7(p);
    });
    return output;
}

void unpack(const BlockLevel& level, Layout layout, std::span<RGBA8> dest) {
    const auto stride = groups(level.width);
    for (std::size_t i = 0; i < level.primary.size(); ++i) {
        Tile tile{};
        if (layout == Layout::bc5_bc7) {
            decodeBC5(level.primary[i], tile);
            const auto r = decodeBC7(level.roughness[i]);
            for (unsigned j = 0; j < 16; ++j)
                tile[j][3] = r[j][1];
        } else
            tile = decodeBC7(level.primary[i]);
        for (unsigned t = 0; t < 16; ++t) {
            const auto x = (i % stride) * 4 + t % 4, y = (i / stride) * 4 + t / 4;
            if (x < level.width && y < level.height)
                dest[y * level.width + x] = tile[t];
        }
    }
}
constexpr Choice methods[]{Choice::fit, Choice::refine, Choice::joint, Choice::box, Choice::vmf};
const ProbeScore& score(const Assessment& a) {
    switch (a.selected) {
    case Choice::fit:
        return a.fit;
    case Choice::refine:
        return a.refined;
    case Choice::joint:
        return a.joint;
    case Choice::box:
        return a.box;
    default:
        return a.vmf;
    }
}

struct Candidate {
    std::vector<BlockLevel> blocks;
    std::vector<RGBA8> decoded;
};
struct Sampler {
    const Packed& original;
    const std::vector<RGBA8>& base;
    const std::array<Candidate, 5>& options;
    bool pair;
    Errors operator()(const Light& ray, double u, double v, double lod) const {
        const auto l = std::size_t(lod);
        Filter f(original.levels[l], original.levels[std::min(l + 1, original.levels.size() - 1)],
                 lod - l, u, v);
        const auto target = std::log1p(reference(original, ray, u, v, std::exp2(lod)));
        Errors residuals{};
        for (unsigned k = 0; k < options.size(); ++k) {
            Sample s;
            for (auto tap : f.taps) {
                const auto i = tap.index;
                s.add(i < base.size() ? base[i] : options[k].decoded[i - base.size()], tap.weight);
            }
            residuals[k < 3 ? k : k + 1] =
                std::log1p(ray.response(pair ? s.normalXY() : s.normalRGB(), s.alpha / 255.)) - target;
        }
        return residuals;
    }
};
} // namespace

std::vector<RGBA8> decodeBlocks(const BlockLevel& level, Layout layout) {
    check(layout);
    const auto w = level.width, h = level.height;
    const auto count = std::uint64_t(groups(w)) * groups(h);
    if (!w || !h || count != level.primary.size() ||
        level.roughness.size() != (layout == Layout::bc5_bc7 ? count : 0) ||
        std::uint64_t(w) * h > std::vector<RGBA8>().max_size())
        throw std::invalid_argument("Invalid block level");
    std::vector<RGBA8> result(std::size_t(w) * h);
    unpack(level, layout, result);
    return result;
}

CompressedChain bakeCompressed(std::span<const Texel> input, std::uint32_t width, std::uint32_t height,
                               CompressionOptions options) {
    check(options.layout);
    CompressedChain out{};
    out.layout = options.layout;
    if (options.method) {
        const auto m = *options.method;
        const auto chain = bake(input, width, height, {m, options.threads});
        out.beforeCompression = out.selected = m == Method::fit     ? Choice::fit
                                               : m == Method::box   ? Choice::box
                                               : m == Method::joint ? Choice::joint
                                               : m == Method::vmf   ? Choice::vmf
                                                                    : Choice::refine;
        for (const auto& level : chain)
            out.levels.push_back(encode(level, out.layout, options.threads));
        return out;
    }
    const auto chain = bakeAdaptive(input, width, height, {{options.threads}, false});
    out.beforeCompression = chain.assessment.single;
    const detail::Packed original(chain.dual.base, chain.fitMips);
    out.levels.push_back(encode(chain.dual.base, out.layout, options.threads));
    const auto base = decodeBlocks(out.levels.front(), out.layout);
    std::array<Candidate, 5> candidates;
    const auto build = [&](unsigned index, std::span<const RGBA8> previous = {}) {
        Candidate c;
        c.decoded.resize(original.pixels.size() - base.size());
        std::size_t offset = 0;
        for (const auto& level : chain.singleMips(methods[index])) {
            const auto count = level.pixels.size();
            c.blocks.push_back(encode(level, out.layout, options.threads,
                                      previous.empty() ? previous : previous.subspan(offset, count)));
            unpack(c.blocks.back(), out.layout, std::span(c.decoded).subspan(offset, count));
            offset += count;
        }
        return c;
    };
    for (unsigned k = 0; k < candidates.size(); ++k)
        candidates[k] = build(k);
    const Sampler sampler{original, base, candidates, out.layout == Layout::bc5_bc7};
    auto a = detail::assess(original, false, true, true, sampler);
    out.selected = a.selected;
    const auto winner =
        std::find(std::begin(methods), std::end(methods), a.selected) - std::begin(methods);
    auto& picked = candidates[winner];
    out.beforeFeedback = score(a);
    // Never move the baseline, and never trade a motion regression for a spatial gain.
    if (options.feedback && a.selected != Choice::vmf && !picked.blocks.empty()) {
        out.attemptedFeedback = true;
        auto trial = build(unsigned(winner), picked.decoded);
        std::swap(trial, picked);
        const auto b = detail::assess(original, false, true, true, sampler);
        if (b.selected == a.selected && score(b).highlight <= score(a).highlight &&
            score(b).motion <= score(a).motion &&
            score(b).highlight + score(b).motion < score(a).highlight + score(a).motion) {
            out.usedFeedback = true;
            a = b;
        } else
            std::swap(picked, trial);
    }
    out.assessment = a;
    for (auto& level : picked.blocks)
        out.levels.push_back(std::move(level));
    return out;
}
} // namespace bglint
