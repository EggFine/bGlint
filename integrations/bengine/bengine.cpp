#include "probe.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <map>
#include <stdexcept>

namespace glintbake::bengine {
namespace {
using be::Texture;
using be::TextureFormat;

bool compatible(const Texture& n, const Texture& m) {
    return n.format == TextureFormat::RGBA8 && m.format == TextureFormat::RGBA8 && !n.srgb && !m.srgb &&
           n.u == m.u && n.v == m.v && n.nearest == m.nearest;
}

bool raw(const Texture& t) {
    return t.width && t.height && t.width <= 16384 && t.height <= 16384 &&
           t.rgba.size() == std::size_t(t.width) * t.height * 4;
}

bool valid(const Texture& n, const Texture& m) {
    if (!compatible(n, m) || !raw(n) || !raw(m) || n.width != m.width || n.height != m.height)
        return false;
    for (std::size_t i = 2; i < n.rgba.size(); i += 4)
        if (n.rgba[i] < 127)
            return false;
    return true;
}

void metadata(Texture& dst, const Texture& src) {
    dst.name = src.name;
    dst.u = src.u;
    dst.v = src.v;
    dst.nearest = src.nearest;
}

std::uint8_t unorm(float v) {
    return std::uint8_t(std::lround(std::clamp(v, 0.f, 1.f) * 255));
}

// Keep the engine's 2x2 reduction and rounding for occlusion, metalness and
// alpha. G is never fed into those channels and is replaced on each level.
Bytes half(const Bytes& src, unsigned w, unsigned h) {
    const auto nw = std::max(1u, w / 2), nh = std::max(1u, h / 2);
    Bytes data(std::size_t(nw) * nh * 4);
    for (unsigned y = 0; y < nh; ++y)
        for (unsigned x = 0; x < nw; ++x)
            for (auto c : {0, 2, 3}) {
                const auto i = (std::size_t(y * 2) * w + x * 2) * 4 + c;
                const auto dx = w > 1 ? 4u : 0u, dy = h > 1 ? w * 4 : 0u;
                data[(std::size_t(y) * nw + x) * 4 + c] =
                    std::uint8_t((src[i] + src[i + dx] + src[i + dy] + src[i + dx + dy] + 2) / 4);
            }
    return data;
}

// Only level zero contributes to bEngine's codec PSNR statistic.
float append(Texture& out, const Bytes& data, unsigned w, unsigned h) {
    const unsigned bw = (w + 3) / 4, bh = (h + 3) / 4;
    auto& level = out.levels.emplace_back(std::size_t(bw) * bh * 16);
    const bool top = out.levels.size() == 1, normal = out.format == TextureFormat::BC5;
    const unsigned channels = normal ? 2u : 4u;
    std::vector<std::uint64_t> error(bh);
    be::parallelFor(bh, [&](std::size_t by) {
        for (unsigned bx = 0; bx < bw; ++bx) {
            be::Block block;
            for (unsigned k = 0; k < 16; ++k) {
                const auto x = std::min(4 * bx + k % 4, w - 1);
                const auto y = std::min(4 * unsigned(by) + k / 4, h - 1);
                std::copy_n(&data[(std::size_t(y) * w + x) * 4], 4, &block[k * 4]);
            }
            const auto bytes = normal ? be::encodeBc5(block) : be::encodeBc7(block);
            std::copy(bytes.begin(), bytes.end(), &level[16 * (by * bw + bx)]);
            if (!top)
                continue;
            const auto decoded = be::decodeBlock(out.format, bytes);
            for (unsigned k = 0; k < 16; ++k)
                if (bx * 4 + k % 4 < w && by * 4 + k / 4 < h)
                    for (unsigned c = 0; c < channels; ++c) {
                        const int diff = int(decoded[4 * k + c]) - block[4 * k + c];
                        error[by] += diff * diff;
                    }
        }
    });
    double total = 0;
    for (auto row : error)
        total += double(row);
    return total > 0 ? float(10 * std::log10(255.0 * 255.0 * w * h * channels / total)) : 99.f;
}

Pair encode(const Texture& n, const Texture& m, Options options, const Pair* stock = nullptr) {
    const auto w = n.width, h = n.height;
    Pair out{};
    metadata(out.normal, n);
    metadata(out.metalRough, m);
    out.normal.width = out.metalRough.width = w;
    out.normal.height = out.metalRough.height = h;
    out.normal.format = TextureFormat::BC5;
    out.metalRough.format = TextureFormat::BC7;
    // Preserve the exact bytes used by stock cooking even for non-unit normals.
    out.choice = options.method == Method::fit ? Choice::fit : Choice::vmf;
    if (stock) {
        out.normalPsnr = stock->normalPsnr;
        out.metalRoughPsnr = stock->metalRoughPsnr;
        out.normal.levels.push_back(stock->normal.levels.front());
        out.metalRough.levels.push_back(stock->metalRough.levels.front());
    } else {
        out.normalPsnr = append(out.normal, n.rgba, w, h);
        out.metalRoughPsnr = append(out.metalRough, m.rgba, w, h);
    }
    if (w == 1 && h == 1)
        return out;

    const auto levels = [&] {
        std::vector<Texel> source(n.rgba.size() / 4);
        for (std::size_t i = 0; i < source.size(); ++i) {
            const auto* p = &n.rgba[i * 4];
            source[i] = {p[0] / 127.5f - 1, p[1] / 127.5f - 1, std::max(0.f, p[2] / 127.5f - 1),
                         m.rgba[4 * i + 1] / 255.f};
        }
        return bake(source, w, h, options);
    }();
    Bytes data;
    for (std::size_t i = 1; i < levels.size(); ++i) {
        const auto& prev = levels[i - 1];
        const auto& level = levels[i];
        data = half(i == 1 ? m.rgba : data, prev.width, prev.height);
        Bytes xy(data.size());
        for (std::size_t k = 0; k < level.pixels.size(); ++k) {
            const auto p = level.pixels[k];
            xy[k * 4] = unorm(.5f * p.x + .5f);
            xy[k * 4 + 1] = unorm(.5f * p.y + .5f);
            data[k * 4 + 1] = unorm(p.roughness);
        }
        append(out.normal, xy, level.width, level.height);
        append(out.metalRough, data, level.width, level.height);
    }
    return out;
}

Pair select(const Texture& n, const Texture& m, Settings settings) {
    if (settings.mode == Mode::fit || settings.mode == Mode::vmf)
        return encode(n, m, {settings.mode == Mode::fit ? Method::fit : Method::vmf, settings.threads});
    if (settings.mode != Mode::automatic)
        throw std::invalid_argument("Unknown bEngine filtering mode");
    Pair stock{n, m};
    stock.normalPsnr = be::cookTexture(stock.normal, be::TextureUse::Normal);
    stock.metalRoughPsnr = be::cookTexture(stock.metalRough, be::TextureUse::Data);
    if (n.nearest || std::min(n.width, n.height) < 12)
        return stock;
    auto vmf = encode(n, m, {Method::vmf, settings.threads}, &stock);
    auto fit = encode(n, m, {Method::fit, settings.threads}, &stock);
    switch (detail::choose(stock, vmf, fit)) {
    case Choice::fit:
        return fit;
    case Choice::vmf:
        return vmf;
    default:
        return stock;
    }
}

using IndexPair = std::pair<std::size_t, std::size_t>;
std::vector<IndexPair> plan(const be::Mesh& mesh) {
    std::map<IndexPair, std::size_t> paired;
    std::vector<std::size_t> uses(mesh.textures.size());
    const auto exists = [&](int i) { return i >= 0 && std::size_t(i) < uses.size(); };
    for (const auto& mat : mesh.materials) {
        const int n = mat.textures[2], m = mat.textures[1];
        for (std::size_t slot = 0; slot < mat.textures.size(); ++slot) {
            const int i = mat.textures[slot];
            if (exists(i) && !(slot == 3 && i == m)) // glTF packed ORM uses R for occlusion
                ++uses[i];
        }
        if (!exists(n) || !exists(m) || n == m || mat.unlit || mat.normalScale != 1 ||
            mat.roughness != 1 || ((mat.uv1Mask >> 1) & 1) != ((mat.uv1Mask >> 2) & 1) ||
            mat.mapping[1].offsetScale != mat.mapping[2].offsetScale ||
            mat.mapping[1].cosSin != mat.mapping[2].cosSin)
            continue;
        ++paired[{n, m}];
    }
    std::vector<IndexPair> jobs;
    for (auto [indices, count] : paired) {
        const auto [n, m] = indices;
        const auto& a = mesh.textures[n];
        const auto& b = mesh.textures[m];
        if (uses[n] == count && uses[m] == count && compatible(a, b) && a.rgba.empty() &&
            b.rgba.empty() && !a.released() && !b.released())
            jobs.push_back(indices);
    }
    return jobs;
}

// Source images include their dimensions. UV and sampler state gate eligibility
// but never alter the encoded bytes. Restore that state from this load's mesh.
std::pair<std::uint64_t, std::uint64_t> keys(const Bytes& a, const Bytes& b, Mode method) {
    constexpr std::uint64_t version = 0x474c494e54000202ull;
    const auto h = be::hashBytes(b, be::hashBytes(a, version ^ (std::uint64_t(method) << 16)));
    return {h | 1ull, (h ^ 0xb3e52b5d713afc40ull) | 1ull};
}
} // namespace

Pair encodePair(const Texture& n, const Texture& m, Settings settings) {
    if (!valid(n, m))
        throw std::invalid_argument("Expected a matching pair of linear RGBA8 material maps");
    return select(n, m, settings);
}

Stats cookPairs(be::Mesh& mesh, const Read& read, const Decode& decode, Settings settings) {
    Stats stats;
    if (be::textureCache().empty())
        return stats;
    for (const auto& [ni, mi] : plan(mesh)) {
        auto& n = mesh.textures[ni];
        auto& m = mesh.textures[mi];
        if (settings.mode == Mode::automatic && n.nearest)
            continue;
        const auto a = read(ni), b = read(mi);
        const auto [nk, mk] = keys(a, b, settings.mode);
        auto cn = be::loadCooked(nk), cm = be::loadCooked(mk);
        if (cn && cm && cn->format == TextureFormat::BC5 && cm->format == TextureFormat::BC7 &&
            !cn->srgb && !cm->srgb && cn->width == cm->width && cn->height == cm->height) {
            metadata(*cn, n);
            metadata(*cm, m);
            cn->cooked = nk;
            cm->cooked = mk;
            n = std::move(*cn);
            m = std::move(*cm);
            be::noteCooked(true, 0, 99);
            be::noteCooked(true, 0, 99);
            ++stats.cached;
            continue;
        }
        Texture x = n, y = m;
        decode(a, x);
        decode(b, y);
        if (!valid(x, y))
            continue; // bEngine will handle the original placeholders
        const auto start = std::chrono::steady_clock::now();
        auto result = select(x, y, settings);
        if (be::storeCooked(nk, result.normal))
            result.normal.cooked = nk;
        if (be::storeCooked(mk, result.metalRough))
            result.metalRough.cooked = mk;
        n = std::move(result.normal);
        m = std::move(result.metalRough);
        const auto seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start);
        be::noteCooked(false, seconds.count(), result.normalPsnr);
        be::noteCooked(false, 0, result.metalRoughPsnr);
        ++stats.baked;
    }
    return stats;
}
} // namespace glintbake::bengine
