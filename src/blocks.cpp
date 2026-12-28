#include "blocks.hpp"
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

namespace bglint::detail {
namespace {
// Pack least significant bit first, without assuming host byte order.
struct Stream {
    Block bytes{};
    unsigned cursor = 0;
    void write(unsigned v, unsigned n) {
        for (unsigned i = 0; i < n; ++i, ++cursor)
            bytes[cursor / 8] |= std::uint8_t(((v >> i) & 1u) << (cursor % 8));
    }
    unsigned read(unsigned n) {
        unsigned v = 0;
        for (unsigned i = 0; i < n; ++i, ++cursor)
            v |= ((bytes[cursor / 8] >> (cursor % 8)) & 1u) << i;
        return v;
    }
};
using Indices = std::array<unsigned, 16>;
constexpr unsigned weights[]{0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64};

RGBA8 mix(RGBA8 a, RGBA8 b, unsigned i) {
    for (unsigned c = 0; c < 4; ++c)
        a[c] = std::uint8_t((a[c] * (64 - weights[i]) + b[c] * weights[i] + 32) >> 6);
    return a;
}
unsigned distance(RGBA8 a, RGBA8 b) {
    unsigned s = 0;
    for (unsigned c = 0; c < 4; ++c) {
        const int d = int(a[c]) - b[c];
        s += d * d;
    }
    return s;
}
using Vector = std::array<double, 4>;
Vector expand(RGBA8 p) {
    return {double(p[0]), double(p[1]), double(p[2]), double(p[3])};
}
// Mode 6 has one shared low bit for all four components of each endpoint.
// Evaluate both parities, optimizing the other seven bits independently.
RGBA8 endpoint(const Vector& v) {
    RGBA8 best{};
    double score = std::numeric_limits<double>::max();
    for (unsigned bit = 0; bit < 2; ++bit) {
        RGBA8 cur{};
        double s = 0;
        for (unsigned c = 0; c < 4; ++c) {
            cur[c] = std::uint8_t(2 * std::clamp(std::lround((v[c] - bit) * .5), 0L, 127L) + bit);
            const double d = v[c] - cur[c];
            s += d * d;
        }
        if (s < score) {
            score = s;
            best = cur;
        }
    }
    return best;
}

std::array<int, 8> ramp(int a, int b) {
    std::array<int, 8> p{a, b, 0, 0, 0, 0, 0, 255};
    const int n = a > b ? 7 : 5;
    for (int i = 1; i < n; ++i)
        p[1 + i] = ((n - i) * a + i * b) / n;
    return p;
}
void encodeBC4(Stream& out, const Tile& src, unsigned c) {
    int lo = 255, hi = 0;
    for (auto& p : src) {
        lo = std::min(lo, int(p[c]));
        hi = std::max(hi, int(p[c]));
    }
    int best = std::numeric_limits<int>::max(), first = 0, last = 0;
    Indices codes{};
    // Test the full ramp and the six-point ramp with explicit zero and one.
    for (int mode = 0; mode < 2; ++mode) {
        int a = mode ? lo : hi, b = mode ? hi : lo;
        if (mode && lo != hi) {
            for (auto& p : src) {
                if (p[c] != 0)
                    a = a == 0 ? p[c] : std::min(a, int(p[c]));
                if (p[c] != 255)
                    b = b == 255 ? p[c] : std::max(b, int(p[c]));
            }
            if (a > b) {
                a = lo;
                b = hi;
            }
        }
        for (int pass = 0; pass < 3; ++pass) {
            const auto table = ramp(a, b);
            int err = 0, aa = 0, ab = 0, bb = 0, ax = 0, bx = 0;
            const int n = a > b ? 7 : 5;
            Indices index{};
            for (unsigned i = 0; i < 16; ++i) {
                const int x = src[i][c];
                int loss = 65536;
                for (unsigned j = 0; j < 8; ++j) {
                    const int d = x - table[j];
                    if (d * d < loss) {
                        loss = d * d;
                        index[i] = j;
                    }
                }
                err += loss;
                if (n == 5 && index[i] >= 6)
                    continue;
                const int v = index[i] == 0 ? 0 : index[i] == 1 ? n : int(index[i]) - 1;
                const int u = n - v;
                aa += u * u;
                ab += u * v;
                bb += v * v;
                ax += u * x * n;
                bx += v * x * n;
            }
            if (err < best) {
                best = err;
                codes = index;
                first = a;
                last = b;
            }
            const double det = aa * bb - ab * ab;
            if (!det || !best)
                break;
            const auto byte = [](double x) { return int(std::clamp(std::lround(x), 0L, 255L)); };
            const int x = byte((bb * ax - ab * bx) / det), y = byte((aa * bx - ab * ax) / det);
            if ((x > y) != (a > b) || (x == a && y == b))
                break;
            a = x;
            b = y;
        }
    }
    out.write(first, 8);
    out.write(last, 8);
    for (auto i : codes)
        out.write(i, 3);
}
} // namespace

Block encodeBC5(const Tile& pixels) {
    Stream stream;
    encodeBC4(stream, pixels, 0);
    encodeBC4(stream, pixels, 1);
    return stream.bytes;
}
void decodeBC5(const Block& bits, Tile& pixels) {
    Stream stream{bits};
    for (unsigned c = 0; c < 2; ++c) {
        const auto a = stream.read(8);
        const auto table = ramp(a, stream.read(8));
        for (auto& p : pixels)
            p[c] = std::uint8_t(table[stream.read(3)]);
    }
}

Block encodeBC7(const Tile& pixels) {
    // Seed with a diameter of the 16 RGBA samples, then alternate exact
    // index assignment and a two-endpoint least squares solve per component.
    RGBA8 a = pixels[0], b = a;
    unsigned diameter = 0;
    for (unsigned i = 1; i < 16; ++i)
        for (unsigned j = 0; j < i; ++j) {
            const auto d = distance(pixels[i], pixels[j]);
            if (d > diameter) {
                diameter = d;
                a = pixels[j];
                b = pixels[i];
            }
        }
    a = endpoint(expand(a));
    b = endpoint(expand(b));
    RGBA8 first{}, last{};
    Indices codes{};
    unsigned best = std::numeric_limits<unsigned>::max();
    for (int pass = 0; pass < 4; ++pass) {
        Tile palette{};
        for (unsigned k = 0; k < 16; ++k)
            palette[k] = mix(a, b, k);
        unsigned error = 0;
        Indices indices{};
        double aa = 0, ab = 0, bb = 0;
        Vector ax{}, bx{};
        for (unsigned i = 0; i < 16; ++i) {
            unsigned loss = std::numeric_limits<unsigned>::max();
            for (unsigned k = 0; k < 16; ++k) {
                const auto d = distance(palette[k], pixels[i]);
                if (d < loss) {
                    loss = d;
                    indices[i] = k;
                }
            }
            error += loss;
            const double v = weights[indices[i]] / 64., u = 1 - v;
            aa += u * u;
            ab += u * v;
            bb += v * v;
            for (unsigned c = 0; c < 4; ++c) {
                ax[c] += u * pixels[i][c];
                bx[c] += v * pixels[i][c];
            }
        }
        if (error >= best)
            break;
        best = error;
        first = a;
        last = b;
        codes = indices;
        const double det = aa * bb - ab * ab;
        if (!error || det < 1e-9)
            break;
        Vector x{}, y{};
        for (unsigned c = 0; c < 4; ++c) {
            x[c] = (bb * ax[c] - ab * bx[c]) / det;
            y[c] = (aa * bx[c] - ab * ax[c]) / det;
        }
        a = endpoint(x);
        b = endpoint(y);
    }
    // The fix-up index in texel zero has no high bit.
    if (codes[0] >= 8) {
        std::swap(first, last);
        for (auto& i : codes)
            i = 15 - i;
    }
    Stream stream;
    stream.write(64, 7);
    for (unsigned c = 0; c < 4; ++c) {
        stream.write(first[c] >> 1, 7);
        stream.write(last[c] >> 1, 7);
    }
    stream.write(first[0] & 1, 1);
    stream.write(last[0] & 1, 1);
    for (unsigned i = 0; i < 16; ++i)
        stream.write(codes[i], i ? 4 : 3);
    return stream.bytes;
}
Tile decodeBC7(const Block& bits) {
    Stream stream{bits};
    if (stream.read(7) != 64)
        throw std::invalid_argument("Expected a bGlint mode-6 BC7 block");
    RGBA8 a{}, b{};
    for (unsigned c = 0; c < 4; ++c) {
        a[c] = std::uint8_t(stream.read(7) << 1);
        b[c] = std::uint8_t(stream.read(7) << 1);
    }
    const auto pa = stream.read(1), pb = stream.read(1);
    for (unsigned c = 0; c < 4; ++c) {
        a[c] |= pa;
        b[c] |= pb;
    }
    Tile out;
    for (unsigned i = 0; i < 16; ++i)
        out[i] = mix(a, b, stream.read(i ? 4 : 3));
    return out;
}
} // namespace bglint::detail
