#include "assessment.hpp"
#include "ktx2.hpp"
#include "png.hpp"
#include <lodepng.h>

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
using namespace bglint;

constexpr auto usage = R"(bGlint v)" BGLINT_VERSION R"(  |  GGX material mipmaps
Usage: bglint normal.png roughness.png --output material.ktx2 [options]

  --method fit|refine|joint|dual|auto|vmf|box
                            fit (default), roughness or joint normal + roughness
                            correction, two lobes, automatic selection, variance
                            or area average
  --legacy                  For auto, restore the 0.5 fit-relative policy
  --no-joint                For auto, restore the 0.4 policy (implies --legacy)
  --max-layers 1|2          For auto, restrict to single-layer candidates or also
                            test dual (default 2). Read assessment.selected in JSON.
  --min-improvement X       For dual/auto, minimum relative RMS gain [0,1] (default 0.1)
  --min-error-drop X        For dual/auto, minimum absolute log RMS gain (default 0.005)
  --json                    Write machine-readable statistics to stdout
  --channel r|g|b|a         Roughness source channel (default r, glTF uses g)
  --flip-y                  Invert the input tangent-space normal Y component
  --threads N               Worker limit from 1 to 64 (default automatic)
  --help                    Show this help
  --version                 Print version

Inputs must be aligned, equal-size 8- or 16-bit PNGs. RGB is the tangent normal in [0,1].
Output is a new linear RGBA8 KTX2 file. RGB = normal, A = perceptual roughness.
Dual creates a 2-layer KTX2 array. Each layer stores XY, roughness and weight.
Refine, joint and auto assume repeat addressing. Auto outputs the selected layout.
)";

struct Args {
    std::string normal, roughness, output;
    Options options;
    unsigned channel = 0, maxLayers = 0;
    bool flip = false, json = false, thresholdSet = false, joint = true, legacy = false;
    std::string_view method = "fit";
    DualOptions dual;
};

Args parse(int argc, char** argv) {
    if (argc < 3)
        throw std::invalid_argument("Expected normal.png and roughness.png. See --help.");
    Args a;
    a.normal = argv[1];
    a.roughness = argv[2];
    for (int i = 3; i < argc; ++i) {
        const std::string key = argv[i];
        if (key == "--json") {
            a.json = true;
            continue;
        }
        if (key == "--legacy") {
            a.legacy = true;
            continue;
        }
        if (key == "--no-joint") {
            a.legacy = true;
            a.joint = false;
            continue;
        }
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
            a.method = v;
            if (v == "fit" || v == "dual" || v == "auto")
                a.options.method = Method::fit;
            else if (v == "joint")
                a.options.method = Method::joint;
            else if (v == "refine")
                a.options.method = Method::refine;
            else if (v == "vmf")
                a.options.method = Method::vmf;
            else if (v == "box")
                a.options.method = Method::box;
            else
                throw std::invalid_argument(
                    "Expected --method fit, refine, joint, dual, auto, vmf or box");
        } else if (key == "--max-layers") {
            if (v != "1" && v != "2")
                throw std::invalid_argument("Expected --max-layers 1 or 2");
            a.maxLayers = unsigned(v[0] - '0');
        } else if (key == "--min-improvement" || key == "--min-error-drop") {
            a.thresholdSet = true;
            const auto end = v.data() + v.size();
            auto& value = key == "--min-improvement" ? a.dual.minImprovement : a.dual.minErrorDrop;
            const auto [ptr, err] = std::from_chars(v.data(), end, value);
            if (err != std::errc{} || ptr != end || !std::isfinite(value) || value < 0 ||
                (key == "--min-improvement" && value > 1))
                throw std::invalid_argument("Invalid value for " + key);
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
    if (!a.joint && a.method != "auto")
        throw std::invalid_argument("--no-joint requires --method auto");
    if (a.legacy && a.method != "auto")
        throw std::invalid_argument("--legacy requires --method auto");
    if (a.maxLayers && a.method != "auto")
        throw std::invalid_argument("--max-layers requires --method auto");
    if (a.thresholdSet && a.method != "dual" && (a.method != "auto" || a.maxLayers == 1))
        throw std::invalid_argument("Split thresholds require dual or auto with two layers");
    if (a.output.empty())
        throw std::invalid_argument("Use --output FILE.ktx2");
    if (std::filesystem::exists(a.output))
        throw std::runtime_error("Output already exists: " + a.output);
    a.dual.threads = a.options.threads;
    return a;
}

std::vector<unsigned char> read(const std::string& path) {
    std::vector<unsigned char> data;
    if (const auto error = lodepng::load_file(data, path))
        throw std::runtime_error(path + ": " + lodepng_error_text(error));
    return data;
}

void report(const Args& a, const Level& src, std::size_t levels, double ms,
            const DualChain* dual = nullptr, const Assessment* assessment = nullptr) {
    const auto layers = dual ? 2 : 1;
    if (!a.json) {
        std::cout << a.output << "  " << src.width << 'x' << src.height << "  " << levels << " levels  "
                  << (assessment ? cli::name(assessment->selected) : a.method) << "  RGBA8_UNORM"
                  << (dual ? " x 2 (XY, roughness, weight)" : "") << "  bake " << ms << " ms\n";
        return;
    }
    std::cout << std::setprecision(9) << "{\"schema\":1,\"method\":\"" << a.method
              << "\",\"width\":" << src.width << ",\"height\":" << src.height
              << ",\"levels\":" << levels << ",\"layers\":" << layers
              << ",\"bytes\":" << std::filesystem::file_size(a.output) << ",\"bake_ms\":" << ms;
    if (assessment)
        std::cout << ",\"max_layers\":" << (assessment->testedDual ? 2 : 1)
                  << ",\"assessment\":" << cli::assessmentJson(*assessment);
    if (dual || (assessment && assessment->testedDual))
        std::cout << ",\"min_improvement\":" << a.dual.minImprovement
                  << ",\"min_error_drop\":" << a.dual.minErrorDrop;
    if (dual) {
        std::cout << ",\"mips\":[";
        unsigned index = 0;
        for (const auto& l : dual->mips) {
            std::size_t split = 0;
            double before = 0, after = 0;
            for (const auto& p : l.pixels) {
                split += p.split();
                before += double(p.singleError) * p.singleError;
                after += double(p.storedError) * p.storedError;
            }
            if (index)
                std::cout << ',';
            std::cout << "{\"lod\":" << ++index << ",\"width\":" << l.width
                      << ",\"height\":" << l.height << ",\"split\":" << split
                      << ",\"single_probe_rmse\":" << std::sqrt(before / l.pixels.size())
                      << ",\"stored_probe_rmse\":" << std::sqrt(after / l.pixels.size()) << '}';
        }
        std::cout << ']';
    }
    std::cout << "}\n";
}
} // namespace

int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--help") {
        std::cout << usage;
        return 0;
    }
    if (argc == 2 && std::string_view(argv[1]) == "--version") {
        std::cout << BGLINT_VERSION << '\n';
        return 0;
    }
    auto args = parse(argc, argv);
    const auto src = cli::decode(read(args.normal), read(args.roughness), args.channel, args.flip);
    const auto start = std::chrono::steady_clock::now();
    const auto elapsed = [&] {
        return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start)
            .count();
    };
    if (args.method == "auto") {
        const auto chain = bakeAdaptive(src.pixels, src.width, src.height,
                                        {args.dual, args.maxLayers != 1, args.joint, !args.legacy});
        const double ms = elapsed();
        const auto choice = chain.assessment.selected;
        if (choice == Choice::dual)
            cli::write_ktx2(args.output, chain.dual);
        else {
            const auto mips = chain.singleMips(choice);
            cli::write_ktx2(args.output, cli::SingleView{chain.dual.base, mips});
        }
        report(args, src, chain.fitMips.size() + 1, ms, choice == Choice::dual ? &chain.dual : nullptr,
               &chain.assessment);
    } else if (args.method == "dual") {
        const auto chain = bglint::bakeDual(src.pixels, src.width, src.height, args.dual);
        const double ms = elapsed();
        bglint::cli::write_ktx2(args.output, chain);
        report(args, src, chain.mips.size() + 1, ms, &chain);
    } else {
        const auto levels = bglint::bake(src.pixels, src.width, src.height, args.options);
        const double ms = elapsed();
        bglint::cli::write_ktx2(args.output, levels);
        report(args, src, levels.size(), ms);
    }
} catch (const std::exception& e) {
    std::cerr << "bglint: " << e.what() << '\n';
    return 1;
}
