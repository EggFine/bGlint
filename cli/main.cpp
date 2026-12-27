#include "ktx2.hpp"
#include <lodepng.h>

#include <algorithm>
#include <charconv>
#include <chrono>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
using namespace glintbake;

constexpr auto usage = R"(GlintBake v)" GLINTBAKE_VERSION R"(  |  GGX material mipmaps
Usage: glintbake normal.png roughness.png --output material.ktx2 [options]

  --method fit|vmf|box      Fit reflected light (default), variance, or box filter
  --channel r|g|b|a         Roughness source channel (default r, glTF uses g)
  --flip-y                  Invert the input tangent-space normal Y component
  --threads N               Worker limit from 1 to 64 (default automatic)
  --help                    Show this help
  --version                 Print version

Inputs must be aligned, equal-size 8- or 16-bit PNGs. RGB is the tangent normal in [0,1].
Output is a new linear RGBA8 KTX2 file. RGB = normal, A = perceptual roughness.
)";

struct Args {
    std::string normal, roughness, output;
    Options options;
    unsigned channel = 0;
    bool flip = false;
};

Args parse(int argc, char** argv) {
    if (argc < 3)
        throw std::invalid_argument("Expected normal.png and roughness.png. See --help.");
    Args a;
    a.normal = argv[1];
    a.roughness = argv[2];
    for (int i = 3; i < argc; ++i) {
        const std::string key = argv[i];
        if (key == "--flip-y") {
            a.flip = true;
            continue;
        }
        if (++i == argc)
            throw std::invalid_argument("Missing argument for " + key);
        const std::string_view v = argv[i];
        if (key == "--output" || key == "-o")
            a.output = v;
        else if (key == "--method") {
            if (v == "fit")
                a.options.method = Method::fit;
            else if (v == "vmf")
                a.options.method = Method::vmf;
            else if (v == "box")
                a.options.method = Method::box;
            else
                throw std::invalid_argument("Expected --method fit, vmf or box");
        } else if (key == "--channel") {
            const auto pos = std::string_view("rgba").find(v);
            if (v.size() != 1 || pos > 3)
                throw std::invalid_argument("Expected --channel r, g, b or a");
            a.channel = unsigned(pos);
        } else if (key == "--threads") {
            auto& n = a.options.threads;
            const auto end = v.data() + v.size();
            const auto [ptr, err] = std::from_chars(v.data(), end, n);
            if (err != std::errc{} || ptr != end || n < 1 || n > 64)
                throw std::invalid_argument("Expected --threads in [1,64]");
        } else
            throw std::invalid_argument("Unknown option " + key);
    }
    if (a.output.empty())
        throw std::invalid_argument("Use --output FILE.ktx2");
    if (std::filesystem::exists(a.output))
        throw std::runtime_error("Output already exists: " + a.output);
    return a;
}

struct Image {
    unsigned w{}, h{}, depth{};
    std::vector<unsigned char> pixels;

    unsigned maxCode() const { return (1u << depth) - 1; }
    unsigned code(std::size_t pixel, unsigned channel) const {
        const auto k = 4 * pixel + channel;
        // LodePNG's 16-bit output is big endian, including on little-endian hosts.
        return depth == 8 ? pixels[k] : (unsigned(pixels[2 * k]) << 8) | pixels[2 * k + 1];
    }
    float unit(std::size_t pixel, unsigned channel) const {
        return float(code(pixel, channel)) / maxCode();
    }
};
Image read(const std::string& path) {
    std::vector<unsigned char> bytes;
    auto check = [&](unsigned error) {
        if (error)
            throw std::runtime_error(path + ": " + lodepng_error_text(error));
    };
    check(lodepng::load_file(bytes, path));
    lodepng::State state;
    Image img;
    check(lodepng_inspect(&img.w, &img.h, &state, bytes.data(), bytes.size()));
    if (std::uint64_t(img.w) * img.h > 8192ull * 8192)
        throw std::runtime_error(path + ": PNG exceeds 64 Mi pixels");
    img.depth = state.info_png.color.bitdepth;
    if (img.depth != 8 && img.depth != 16)
        throw std::runtime_error(path + ": use 8- or 16-bit PNG channels");
    check(lodepng::decode(img.pixels, img.w, img.h, bytes, LCT_RGBA, img.depth));
    return img;
}

Level load(const Args& a) {
    auto n = read(a.normal), r = read(a.roughness);
    if (n.w != r.w || n.h != r.h)
        throw std::invalid_argument("Input image dimensions differ");
    Level src{n.w, n.h, {}};
    const auto count = std::size_t(n.w) * n.h;
    src.pixels.reserve(count);
    for (std::size_t i = 0; i < count; ++i) {
        const auto x = 2 * n.unit(i, 0) - 1, y = 2 * n.unit(i, 1) - 1;
        if (n.code(i, 2) < n.maxCode() / 2)
            throw std::invalid_argument(
                "Normal map contains negative Z. Expected RGB tangent normals.");
        const auto z = std::max(0.f, 2 * n.unit(i, 2) - 1);
        src.pixels.push_back({x, a.flip ? -y : y, z, r.unit(i, a.channel)});
    }
    return src;
}

} // namespace

int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--help") {
        std::cout << usage;
        return 0;
    }
    if (argc == 2 && std::string_view(argv[1]) == "--version") {
        std::cout << GLINTBAKE_VERSION << '\n';
        return 0;
    }
    auto args = parse(argc, argv);
    const auto src = load(args);
    const auto start = std::chrono::steady_clock::now();
    const auto levels = glintbake::bake(src.pixels, src.width, src.height, args.options);
    const auto ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start);
    glintbake::cli::write_ktx2(args.output, levels);
    std::cout << args.output << "  " << src.width << 'x' << src.height << "  " << levels.size()
              << " levels  RGBA8_UNORM  bake " << ms.count() << " ms\n";
} catch (const std::exception& e) {
    std::cerr << "glintbake: " << e.what() << '\n';
    return 1;
}
