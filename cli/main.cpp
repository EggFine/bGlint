#include "assessment.hpp"
#include "inspect.hpp"
#include "ktx2.hpp"
#include "png.hpp"
#include <bglint/atlas.hpp>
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
#include <utility>

namespace {
using namespace bglint;

constexpr auto usage = R"(bGlint v)" BGLINT_VERSION R"(  |  GGX material mipmaps
Usage: bglint normal.png roughness.png --output material.ktx2 [options]

  --method fit|refine|joint|dual|auto|vmf|box
                            fit (default), roughness or joint normal + roughness
                            correction, two lobes, automatic selection, variance
                            or area average
  --method ellipse          Two-layer anisotropic GGX, use glintEllipse
  --guard-study             Evaluate frozen candidates with --method guarded --json, no output change
  --method guarded          Inspect radial vs single, export one with layout in JSON
  --comparison-output FILE  Export the other layout with guarded JSON for motion review
  --method radial           Single RGBA8, normal length stores tail correction (glintRadial)
  --method directional      Single RGBA8 (normal XY, off-peak R, peak R)
                            Requires glintDirectional and repeat addressing
  --format rgba8|bc7|bc5-bc7  Linear RGBA8 (default), BC7 RGBA or BC5 XY + BC7 roughness
  --roughness-output FILE   Second KTX2 for bc5-bc7 (angular ZW in RG, else roughness G)
  --islands ID.png          Bake isolated UV charts, red ID 0 = unused. Clamp to edge.
  --atlas-taps N            Derive island padding for glintAtlasLod [1,16]
  --padding N               Required chart gutter per level [0,32] (default 1)
  --address clamp|repeat    Clamp only supports uncompressed fit, box and vmf
  --perceptual              Filter across BC block edges and mips in compressed auto
  --feedback                Try experimental error feedback in compressed auto mode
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
Default output is a new linear RGBA8 KTX2 file. RGB = normal, A = perceptual roughness.
Dual creates a 2-layer KTX2 array. Each layer stores XY, roughness and weight.
Refine, joint and auto assume repeat addressing. Auto outputs the selected layout.
)";

struct Args {
    std::string normal, roughness, output;
    std::string roughOutput, islands, comparison;
    std::string_view address;
    unsigned padding = 1, atlasTaps = 0;
    bool study = false;
    bool explicitPadding = false;
    std::string_view format = "rgba8";
    bool feedback = false, perceptual = false;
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
        if (key == "--guard-study") {
            a.study = true;
            continue;
        }
        if (key == "--json") {
            a.json = true;
            continue;
        }
        if (key == "--perceptual") {
            a.perceptual = true;
            continue;
        }
        if (key == "--feedback") {
            a.feedback = true;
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
        else if (key == "--comparison-output") {
            if (v.empty() || !a.comparison.empty())
                throw std::invalid_argument("Expected one comparison file");
            a.comparison = v;
        } else if (key == "--islands") {
            if (v.empty())
                throw std::invalid_argument("Missing UV chart map");
            a.islands = v;
        } else if (key == "--address") {
            if (v != "clamp" && v != "repeat")
                throw std::invalid_argument("Expected clamp or repeat");
            a.address = v;
        } else if (key == "--atlas-taps") {
            auto [ptr, ec] = std::from_chars(v.data(), v.data() + v.size(), a.atlasTaps);
            if (ec != std::errc{} || ptr != v.data() + v.size() || !a.atlasTaps || a.atlasTaps > 16)
                throw std::invalid_argument("Expected --atlas-taps in [1,16]");
        } else if (key == "--padding") {
            a.explicitPadding = true;
            auto [ptr, ec] = std::from_chars(v.data(), v.data() + v.size(), a.padding);
            if (ec != std::errc{} || ptr != v.data() + v.size() || a.padding > 32)
                throw std::invalid_argument("Expected --padding in [0,32]");
        } else if (key == "--roughness-output")
            a.roughOutput = v;
        else if (key == "--format") {
            if (v != "rgba8" && v != "bc7" && v != "bc5-bc7")
                throw std::invalid_argument("Unknown --format");
            a.format = v;
        } else if (key == "--method") {
            a.method = v;
            if (v == "fit" || v == "dual" || v == "auto" || v == "directional" || v == "radial" ||
                v == "guarded" || v == "ellipse")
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
                throw std::invalid_argument("Expected --method fit, refine, joint, dual, auto, vmf, "
                                            "box, directional, ellipse, guarded or radial");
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
    if (!a.comparison.empty() &&
        (a.method != "guarded" || !a.json || a.output == a.comparison ||
         std::filesystem::exists(a.comparison)))
        throw std::invalid_argument("--comparison-output requires guarded JSON and a new file");
    if (a.study && (a.method != "guarded" || !a.json))
        throw std::invalid_argument("--guard-study requires guarded JSON");
    if ((a.method == "guarded" || a.method == "ellipse") && a.format != "rgba8")
        throw std::invalid_argument("Guarded and ellipse require RGBA8");
    if (a.atlasTaps) {
        const auto required = atlasPadding(a.atlasTaps);
        if (a.islands.empty() || (a.explicitPadding && a.padding < required))
            throw std::invalid_argument("Atlas taps require islands with sufficient padding");
        if (!a.explicitPadding)
            a.padding = required;
    }
    if (a.explicitPadding && a.islands.empty())
        throw std::invalid_argument("--padding requires --islands");
    if (!a.islands.empty()) {
        if (a.address == "repeat")
            throw std::invalid_argument("UV charts require clamp addressing");
        a.address = "clamp";
    }
    if (a.address == "clamp" &&
        (a.format != "rgba8" || (a.method != "fit" && a.method != "box" && a.method != "vmf")))
        throw std::invalid_argument("Clamp requires uncompressed fit, box or vmf");
    if ((a.format == "bc5-bc7") != !a.roughOutput.empty())
        throw std::invalid_argument("--format bc5-bc7 requires a separate --roughness-output FILE");
    if (!a.roughOutput.empty() && (a.roughOutput == a.output || std::filesystem::exists(a.roughOutput)))
        throw std::invalid_argument("Choose a distinct new roughness file");
    if (a.format != "rgba8" && (a.maxLayers == 2 || a.method == "dual" || a.legacy || a.thresholdSet))
        throw std::invalid_argument("Compressed formats require single-layer methods or guarded auto");
    if (a.perceptual && (a.method != "auto" || a.format == "rgba8" || a.feedback))
        throw std::invalid_argument("--perceptual requires compressed auto without --feedback");
    if (a.feedback && (a.method != "auto" || a.format == "rgba8"))
        throw std::invalid_argument("--feedback requires compressed auto");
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
void saveCompressed(const Args& a, const CompressedChain& chain, double ms) {
    cli::write_ktx2(a.output, cli::BlockView{chain});
    if (!a.roughOutput.empty()) {
        try {
            cli::write_ktx2(a.roughOutput, cli::BlockView{chain, true});
        } catch (...) {
            std::error_code ec;
            std::filesystem::remove(a.output, ec);
            throw;
        }
    }
    const auto first = std::filesystem::file_size(a.output);
    const auto second = a.roughOutput.empty() ? 0 : std::filesystem::file_size(a.roughOutput);
    if (!a.json) {
        std::cout << a.output;
        if (second)
            std::cout << " + " << a.roughOutput;
        std::cout << "  " << a.format << "  " << cli::name(chain.selected) << "  " << first + second
                  << " bytes  " << ms << " ms\n";
        return;
    }
    const auto& base = chain.levels.front();
    std::cout << std::setprecision(9) << R"({"schema":2,"format":")" << a.format << R"(","method":")"
              << a.method << R"(","width":)" << base.width << ",\"height\":" << base.height
              << ",\"layers\":1,\"levels\":" << chain.levels.size() << ",\"bytes\":" << first + second
              << ",\"primary_bytes\":" << first << ",\"roughness_bytes\":" << second
              << ",\"bake_ms\":" << ms;
    std::cout << ',' << cli::compressedFields(chain) << "}\n";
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
    unsigned maskW = 0, maskH = 0;
    std::vector<std::uint16_t> islands;
    if (!args.islands.empty())
        islands = cli::decodeIslands(read(args.islands), maskW, maskH);
    auto src = cli::decode(read(args.normal), read(args.roughness), args.channel, args.flip,
                           8192ull * 8192, islands);
    if (!islands.empty() && (maskW != src.width || maskH != src.height))
        throw std::invalid_argument("UV mask dimensions differ");
    const auto start = std::chrono::steady_clock::now();
    const auto elapsed = [&] {
        return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start)
            .count();
    };
    if (args.address == "clamp") {
        AtlasChain result;
        if (islands.empty())
            result.levels = bakeOwned(std::move(src), args.options);
        else
            result = bakeAtlas(src.pixels, islands, src.width, src.height,
                               {args.options.method, args.padding, args.options.threads});
        const auto ms = elapsed();
        cli::write_ktx2(args.output, cli::SingleView{result.levels.front(),
                                                     std::span(result.levels).subspan(1), true});
        const char* reason = result.stop == AtlasStop::complete             ? "complete"
                             : result.stop == AtlasStop::overlappingPadding ? "overlapping_padding"
                                                                            : "mixed_footprint";
        if (args.json)
            std::cout << R"({"schema":4,"address":"clamp","method":")" << args.method
                      << R"(","levels":)" << result.levels.size() << R"(,"width":)"
                      << result.levels.front().width << R"(,"height":)" << result.levels.front().height
                      << R"(,"layers":1,"padding":)" << (islands.empty() ? 0 : args.padding)
                      << R"(,"atlas_taps":)" << args.atlasTaps << R"(,"stop":")" << reason
                      << R"(","max_lod":)" << result.levels.size() - 1 << R"(,"bytes":)"
                      << std::filesystem::file_size(args.output) << R"(,"bake_ms":)" << ms << "}\n";
        else
            std::cout << args.output << " clamp, max LOD " << result.levels.size() - 1 << "  " << reason
                      << "\n";
    } else if (args.format != "rgba8" && (args.method == "directional" || args.method == "radial")) {
        const auto layout = args.format == "bc7" ? Layout::bc7 : Layout::bc5_bc7;
        const auto data = (args.method == "radial" ? bakeRadial : bakeDirectional)(
            src.pixels, src.width, src.height, args.options.threads);
        const auto chain = compressAngles(data, layout, args.options.threads);
        saveCompressed(args, chain, elapsed());
    } else if (args.format != "rgba8") {
        CompressionOptions opts;
        opts.layout = args.format == "bc7" ? Layout::bc7 : Layout::bc5_bc7;
        opts.threads = args.options.threads;
        opts.feedback = args.feedback;
        opts.perceptual = args.perceptual;
        if (args.method != "auto")
            opts.method = args.options.method;
        const auto chain = bakeCompressed(src.pixels, src.width, src.height, opts);
        saveCompressed(args, chain, elapsed());
    } else if (args.method == "ellipse") {
        auto chain = bakeAnisotropic(src.pixels, src.width, src.height, args.options.threads);
        const auto ms = elapsed();
        cli::write_ktx2(args.output, chain);
        std::size_t shaped = 0;
        for (auto& level : chain)
            for (auto p : level.pixels)
                shaped += (p.stretch[0] != 128 || p.stretch[1] != 128);
        if (args.json)
            std::cout
                << R"({"schema":6,"method":"ellipse","layout":"ellipse-xyz-r-q-v1","layers":2,"levels":)"
                << chain.size() << R"(,"width":)" << src.width << R"(,"height":)" << src.height
                << R"(,"shaped":)" << shaped << R"(,"bytes":)"
                << std::filesystem::file_size(args.output) << R"(,"bake_ms":)" << ms << "}\n";
        else
            std::cout << args.output << "  glintEllipse  " << shaped << " shaped texels\n";
    } else if (args.method == "guarded") {
        const auto source =
            bakeAdaptive(src.pixels, src.width, src.height, {{args.options.threads}, false});
        const auto radial = makeRadial(source, args.options.threads);
        const auto started = elapsed();
        auto audit = inspect(source, radial);
        const auto ms = elapsed();
        GuardStudy study{};
        if (args.study)
            study = studyGuard(source, radial, audit);
        const auto extra = elapsed() - ms;
        const auto emit = [&](const std::string& path, bool useRadial) {
            if (useRadial)
                cli::write_ktx2(path, radial);
            else
                cli::write_ktx2(path, cli::SingleView{source.dual.base, source.singleMips(radial.peak)});
        };
        emit(args.output, audit.radial);
        if (!args.comparison.empty()) {
            try {
                emit(args.comparison, !audit.radial);
            } catch (...) {
                std::error_code ignored;
                std::filesystem::remove(args.output, ignored);
                throw;
            }
        }
        const auto layout = audit.radial ? "radial-xyz-peak-v1" : "single-xyz-r-v1";
        if (args.json) {
            std::cout << R"({"schema":5,"method":"guarded","layout":")" << layout
                      << R"(","peak_source":")" << cli::name(radial.peak) << R"(","width":)"
                      << src.width << R"(,"height":)" << src.height << R"(,"layers":1,"levels":)"
                      << radial.levels.size() << R"(,"bytes":)"
                      << std::filesystem::file_size(args.output) << R"(,"bake_ms":)" << ms
                      << R"(,"inspection":)" << cli::inspectionJson(audit);
            if (!args.comparison.empty())
                std::cout << R"(,"comparison_layout":")"
                          << (audit.radial ? "single-xyz-r-v1" : "radial-xyz-peak-v1") << '"';
            if (args.study)
                std::cout << std::boolalpha << R"(,"study":{"fixed":)" << study.fixed
                          << R"(,"supplemental":)" << study.supplemental << R"(,"count":)"
                          << study.count << R"(,"risks":)" << study.risks << R"(,"gain":)" << study.gain
                          << R"(,"stability":)" << study.stability << R"(,"inspect_ms":)"
                          << ms - started << R"(,"extra_ms":)" << extra << '}';
            std::cout << "}\n";
        } else
            std::cout << args.output << "  " << layout << "  "
                      << (audit.radial ? "glintRadial" : "glintSingle") << "\n";
    } else if (args.method == "directional" || args.method == "radial") {
        const bool radial = args.method == "radial";
        const auto source =
            bakeAdaptive(src.pixels, src.width, src.height, {{args.options.threads}, false});
        const auto chain = (radial ? makeRadial : makeDirectional)(source, args.options.threads);
        RadialAudit audit{};
        if (radial && args.json)
            audit = auditRadial(source, chain);
        const auto ms = elapsed();
        cli::write_ktx2(args.output, chain);
        if (args.json) {
            std::cout
                << (radial
                        ? R"({"schema":3,"method":"radial","layout":"radial-xyz-peak-v1",)"
                        : R"({"schema":3,"method":"directional","layout":"directional-xy-tail-peak-v1",)")
                << R"("peak_source":")" << cli::name(chain.peak) << R"(","width":)" << src.width
                << R"(,"height":)" << src.height << R"(,"levels":)" << chain.levels.size()
                << R"(,"layers":1,"bytes":)" << std::filesystem::file_size(args.output)
                << R"(,"bake_ms":)" << ms;
            if (radial)
                std::cout << R"(,"audit":{"directions":)" << audit.directions << R"(,"risky":)"
                          << audit.risky << R"(,"worst_increase":)" << audit.worstIncrease << "}";
            std::cout << "}\n";
        } else {
            std::cout << args.output << "  " << src.width << 'x' << src.height << "  "
                      << chain.levels.size() << " levels  "
                      << (radial ? "radial RGBA8  glintRadial"
                                 : "directional RGBA8 (XY, tail, peak)  glintDirectional")
                      << "  bake " << ms << " ms\n";
        }
    } else if (args.method == "auto") {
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
        const auto levels = bglint::bakeOwned(std::move(src), args.options);
        const double ms = elapsed();
        bglint::cli::write_ktx2(args.output, levels);
        report(args, levels.front(), levels.size(), ms);
    }
} catch (const std::exception& e) {
    std::cerr << "bglint: " << e.what() << '\n';
    return 1;
}
