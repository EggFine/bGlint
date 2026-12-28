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

void unpack(const BlockLevel& level, Layout layout, std::span<RGBA8> dest, bool angles = false) {
    const auto stride = groups(level.width);
    for (std::size_t i = 0; i < level.primary.size(); ++i) {
        Tile tile{};
        if (layout == Layout::bc5_bc7) {
            decodeBC5(level.primary[i], tile);
            const auto r = decodeBC7(level.roughness[i]);
            for (unsigned j = 0; j < 16; ++j) {
                if (angles)
                    tile[j][2] = r[j][0];
                tile[j][3] = r[j][1];
            }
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
// Evaluate a counterfactual replacement at each block. Neighbor taps and the
// adjacent mip are frozen for this pass. Re-evaluate the assembled texture
// independently against source texels before committing any replacements.
std::array<std::size_t, 4> decideBlocks(const Packed& target, const std::vector<RGBA8>& base,
                                        const Candidate& original, Candidate& trial, unsigned threads,
                                        CompressedChain& out, const std::array<Candidate, 5>& options) {
    const bool pair = out.layout == Layout::bc5_bc7;
    const Light lights[] = {{0, 5, 13},    {0, 16, 87}, {16, -7, 202},  {60, -36, 301},
                            {72, -58, 64}, {69, 41, 9}, {49, -18, 137}, {25, 19, 10}};
    const std::array<const Candidate*, 6> choices{&options[0], &options[1], &options[2],
                                                  &options[3], &options[4], &trial};
    const auto winner = std::size_t(&original - options.data());
    // Only change levels observable by the independent [0, 3.8] LOD pass.
    std::array<std::size_t, 4> changes{};
    for (std::size_t k = 0; k < trial.blocks.size(); ++k) {
        if (k >= changes.size()) {
            trial.blocks[k] = original.blocks[k];
            continue;
        }
        auto& blocks = trial.blocks[k];
        const auto grid = target.levels[k + 1];
        const auto stride = groups(grid.w);
        std::vector<std::array<double, 6>> scores(blocks.primary.size());
        parallel(scores.size(), threads, [&](std::size_t id) {
            const auto x = (id % stride) * 4, y = (id / stride) * 4;
            // Shift a 4x4 stratified pattern by a fraction of a texel.
            // The four outermost tracks deliberately touch block boundaries.
            for (unsigned i = 0; i < 20; ++i) {
                double prev[6]{};
                for (unsigned shift = 0; shift < 2; ++shift) {
                    const double dx = std::min<double>(grid.w - x, i < 16 ? (i % 4) + .31
                                                                          : (i == 16   ? 0
                                                                             : i == 17 ? 4
                                                                                       : 2.3));
                    const double dy = std::min<double>(grid.h - y, i < 16 ? (i / 4) + .27
                                                                          : (i == 18   ? 0
                                                                             : i == 19 ? 4
                                                                                       : 1.7));
                    const double u = fraction((x + dx + .36 * shift) / grid.w),
                                 v = fraction((y + dy + .27 * shift) / grid.h);
                    const auto other = i % 2 ? k : std::min(k + 2, target.levels.size() - 1);
                    const Filter f(grid, target.levels[other], .28, u, v);
                    Sample ref, samples[6]{};
                    for (auto tap : f.taps) {
                        const auto offset = tap.index - grid.offset;
                        const bool local =
                            tap.index >= grid.offset && offset < std::size_t(grid.w) * grid.h &&
                            (offset % grid.w) / 4 == x / 4 && (offset / grid.w) / 4 == y / 4;
                        ref.add(target.pixels[tap.index], tap.weight);
                        const auto a = tap.index < base.size()
                                           ? base[tap.index]
                                           : original.decoded[tap.index - base.size()];
                        for (unsigned m = 0; m < 6; ++m)
                            samples[m].add(local ? choices[m]->decoded[tap.index - base.size()] : a,
                                           tap.weight);
                    }
                    const auto& ray = lights[(i * 3 + i / 4) % 8];
                    const double footprint = std::exp2(k + 1 + (i % 2 ? -.28 : .28));
                    const double goal =
                        std::log1p(k < 4 ? reference(target, ray, u, v, footprint)
                                         : ray.response(ref.normalRGB(), ref.alpha / 255.));
                    for (unsigned m = 0; m < 6; ++m) {
                        const auto& a = samples[m];
                        const double residual =
                            std::log1p(
                                ray.response(pair ? a.normalXY() : a.normalRGB(), a.alpha / 255.)) -
                            goal;
                        scores[id][m] +=
                            square(residual) + (shift ? .5 * square(residual - prev[m]) : 0);
                        prev[m] = residual;
                    }
                }
            }
        });
        for (std::size_t i = 0; i < scores.size(); ++i) {
            auto best = winner;
            for (std::size_t m = 0; m < 6; ++m)
                if (scores[i][m] < scores[i][best])
                    best = m;
            out.initialLoss += scores[i][winner];
            out.finalLoss += scores[i][best];
            if (best != winner)
                ++changes[k];
            if (best < 5) {
                blocks.primary[i] = choices[best]->blocks[k].primary[i];
                if (pair)
                    blocks.roughness[i] = choices[best]->blocks[k].roughness[i];
            }
        }
    }
    for (auto n : changes)
        out.optimizedBlocks += n;
    std::size_t offset = 0;
    for (const auto& blocks : trial.blocks) {
        const auto size = std::size_t(blocks.width) * blocks.height;
        unpack(blocks, out.layout, std::span(trial.decoded).subspan(offset, size));
        offset += size;
    }
    return changes;
}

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

static std::vector<RGBA8> decode(const BlockLevel& level, Layout layout, bool angles) {
    check(layout);
    const auto w = level.width, h = level.height;
    const auto count = std::uint64_t(groups(w)) * groups(h);
    if (!w || !h || count != level.primary.size() ||
        level.roughness.size() != (layout == Layout::bc5_bc7 ? count : 0) ||
        std::uint64_t(w) * h > std::vector<RGBA8>().max_size())
        throw std::invalid_argument("Invalid block level");
    std::vector<RGBA8> result(std::size_t(w) * h);
    unpack(level, layout, result, angles);
    return result;
}

std::vector<RGBA8> decodeBlocks(const BlockLevel& level, Layout layout) {
    return decode(level, layout, false);
}
std::vector<RGBA8> decodeAngleBlocks(const BlockLevel& level, Layout layout) {
    return decode(level, layout, true);
}
namespace {
struct EncodedTile {
    Block first{}, second{};
    Tile decoded{};
    EncodedTile(Tile tile, bool pair) {
        if (!pair) {
            first = encodeBC7(tile);
            decoded = decodeBC7(first);
        } else {
            first = encodeBC5(tile);
            decodeBC5(first, decoded);
            for (auto& p : tile)
                p = {p[2], p[3], p[2], p[3]};
            second = encodeBC7(tile);
            const auto zw = decodeBC7(second);
            for (unsigned i = 0; i < 16; ++i) {
                decoded[i][2] = zw[i][0];
                decoded[i][3] = zw[i][1];
            }
        }
    }
};

// Favor the filtered material response, with a small penalty on code errors
// to constrain behavior outside the probe set. Compare decoded candidates.
double angularLoss(const Tile& ref, const Tile& test, bool radial) {
    static const Light lights[] = {{0, 0, 0},    {38, -31, 77}, {65, -52, 161}, {68, 49, 9},
                                   {68, 49, 99}, {68, 49, 189}, {68, 49, 279}};
    double sum = 0;
    for (unsigned i = 0; i < 16; ++i) {
        Sample a, b;
        a.add(ref[i], 1);
        b.add(test[i], 1);
        for (unsigned c = 0; c < 4; ++c)
            sum += .01 * square((int(ref[i][c]) - test[i][c]) / 255.);
        for (const auto& ray : lights) {
            auto value = [&](Sample s) {
                const auto n = radial ? s.normalRGB() : s.normalXY();
                const auto nh = float(n.dot(ray.h));
                const auto r =
                    radial ? radialRoughness(nh, float(ray.v.dot(ray.l)),
                                             float((s.rgb * (1 / 127.5) + Vec{-1, -1, -1}).length()),
                                             float(s.alpha / 255.))
                           : directionalRoughness(nh, float(s.rgb.z / 255.), float(s.alpha / 255.));
                return std::log1p(ray.response(n, r));
            };
            sum += square(value(a) - value(b));
        }
    }
    return sum;
}
} // namespace

CompressedChain compressAngles(const DirectionalChain& input, Layout layout, unsigned threads) {
    check(layout);
    if (input.levels.empty() ||
        (input.layout != DirectionalLayout::radial && input.layout != DirectionalLayout::xy))
        throw std::invalid_argument("Missing or invalid angular chain");
    CompressedChain out{};
    out.layout = layout;
    out.selected = out.beforeCompression = input.peak;
    out.angles = input.layout;
    const bool pair = layout == Layout::bc5_bc7, radial = input.layout == DirectionalLayout::radial;
    unsigned w = input.levels.front().width, h = input.levels.front().height;
    if (input.levels.size() != std::bit_width(std::max(w, h)))
        throw std::invalid_argument("Incomplete angular chain");
    for (const auto& level : input.levels) {
        if (!w || !h || level.width != w || level.height != h ||
            std::uint64_t(w) * h != level.pixels.size())
            throw std::invalid_argument("Invalid angular level");
        const auto stride = groups(w), count = stride * groups(h);
        BlockLevel dst{w, h, std::vector<Block>(count), {}};
        if (pair)
            dst.roughness.resize(count);
        std::vector<std::array<double, 2>> losses(count);
        parallel(count, threads, [&](std::size_t i) {
            Tile ref{};
            for (unsigned t = 0; t < 16; ++t) {
                const auto x = std::min<std::size_t>(w - 1, (i % stride) * 4 + t % 4);
                const auto y = std::min<std::size_t>(h - 1, (i / stride) * 4 + t / 4);
                ref[t] = level.pixels[y * w + x];
            }
            const EncodedTile first(ref, pair);
            Tile trial = ref;
            for (unsigned j = 0; j < 16; ++j)
                for (unsigned c = 0; c < 4; ++c) {
                    int v = ref[j][c], d = std::clamp(v - first.decoded[j][c], -16, 16);
                    trial[j][c] = std::uint8_t(std::clamp(v + d / 2, 0, 255));
                }
            const EncodedTile other(trial, pair);
            const double a = angularLoss(ref, first.decoded, radial),
                         b = angularLoss(ref, other.decoded, radial);
            const auto& chosen = b < a ? other : first;
            dst.primary[i] = chosen.first;
            if (pair)
                dst.roughness[i] = chosen.second;
            losses[i] = {a, std::min(a, b)};
        });
        for (auto [a, b] : losses) {
            out.initialLoss += a;
            out.finalLoss += b;
            out.optimizedBlocks += b < a;
        }
        out.levels.push_back(std::move(dst));
        w = std::max(1u, w / 2);
        h = std::max(1u, h / 2);
    }
    return out;
}

CompressedChain bakeCompressed(std::span<const Texel> input, std::uint32_t width, std::uint32_t height,
                               CompressionOptions options) {
    check(options.layout);
    if (options.perceptual && (options.method || options.feedback))
        throw std::invalid_argument("Perceptual refinement requires auto without feedback");
    CompressedChain out{};
    out.perceptual = options.perceptual;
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
    if ((options.perceptual || (options.feedback && a.selected != Choice::vmf)) &&
        !picked.blocks.empty()) {
        out.attemptedFeedback = true;
        auto trial = build(unsigned(winner), picked.decoded);
        std::array<std::size_t, 4> changes{};
        if (options.perceptual)
            changes = decideBlocks(detail::Packed(chain.dual.base, chain.singleMips(a.selected)), base,
                                   picked, trial, options.threads, out, candidates);
        const auto accept = [&] {
            const auto b = detail::assess(original, false, true, true, sampler);
            if (b.selected != a.selected ||
                (options.perceptual && score(b).regressions > score(a).regressions) ||
                score(b).highlight > score(a).highlight || score(b).motion > score(a).motion ||
                score(b).highlight + score(b).motion >= score(a).highlight + score(a).motion)
                return false;
            out.usedFeedback = true;
            a = b;
            return true;
        };
        std::swap(trial, picked);
        if (accept())
            out.appliedBlocks = out.optimizedBlocks;
        else {
            std::swap(picked, trial);
            // Keep the same veto at every step. A poor level need not discard
            // gains on other levels. Neighbors reflect all accepted changes.
            std::size_t offset = 0;
            for (std::size_t k = 0; k < std::min(changes.size(), picked.blocks.size()); ++k) {
                const auto n = std::size_t(picked.blocks[k].width) * picked.blocks[k].height;
                if (changes[k]) {
                    const auto exchange = [&] {
                        std::swap(picked.blocks[k], trial.blocks[k]);
                        auto first = picked.decoded.begin() + offset;
                        std::swap_ranges(first, first + n, trial.decoded.begin() + offset);
                    };
                    exchange();
                    if (accept())
                        out.appliedBlocks += changes[k];
                    else
                        exchange();
                }
                offset += n;
            }
        }
    }
    out.assessment = a;
    for (auto& level : picked.blocks)
        out.levels.push_back(std::move(level));
    return out;
}
} // namespace bglint
