#include "assessment.hpp"
#include "inspect.hpp"
// One WebAssembly reactor per job. All buffers live until the worker exits.
#include "ktx2.hpp"
#include "png.hpp"
#include <stdexcept>
#include <string>

namespace {
using namespace bglint;
using Buffer = std::vector<unsigned char>;
Buffer normal, roughness, output;
Level source{};
AdaptiveChain candidates;
DirectionalChain radial;
CompressedChain blocks;
std::string error, report;
constexpr std::size_t maxPixels = 2048 * 2048;
constexpr std::size_t maxBytes = 32 * 1024 * 1024;
} // namespace
#define API(name) extern "C" __attribute__((export_name(#name)))

API(input) unsigned char* prepare(int slot, unsigned bytes) try {
    if (bytes > maxBytes || !bytes || (slot != 0 && slot != 1))
        return nullptr;
    auto& dst = slot == 0 ? normal : roughness;
    dst.resize(bytes);
    return dst.data();
} catch (...) {
    return nullptr;
}

API(decode) int load(unsigned channel, int flip) try {
    source = cli::decode(normal, roughness, channel, flip != 0, maxPixels);
    Buffer().swap(normal);
    Buffer().swap(roughness);
    return 1;
} catch (const std::exception& e) {
    error = e.what();
    return 0;
}

API(compare) const char* compare(float minImprovement, float minDrop) try {
    // The base and the GGX fit are shared by the candidate exports.
    candidates =
        bakeAdaptive(source.pixels, source.width, source.height, {{1, minImprovement, minDrop}, true});
    radial = makeRadial(candidates, 1);
    const auto audit = inspect(candidates, radial);
    const auto risk = audit.legacy;
    report = cli::assessmentJson(candidates.assessment);
    report.pop_back();
    report += R"(,"radial_audit":{"directions":)" + std::to_string(risk.directions) + R"(,"risky":)" +
              std::to_string(risk.risky) + R"(,"worst_increase":)" +
              std::to_string(risk.worstIncrease) + R"(},"inspection":)" + cli::inspectionJson(audit) +
              "}";
    return report.c_str();
} catch (const std::exception& e) {
    error = e.what();
    return nullptr;
}

API(encode) unsigned char* encode(unsigned method) try {
    if (candidates.dual.base.pixels.empty() || method > 8)
        throw std::invalid_argument("Invalid job");
    output.clear();
    const auto append = [](std::span<const unsigned char> bytes) {
        output.insert(output.end(), bytes.begin(), bytes.end());
    };
    if (method == 8) {
        cli::emit_ktx2(append, bakeAnisotropic(source.pixels, source.width, source.height, 1));
    } else if (method == 7) {
        cli::emit_ktx2(append, radial);
    } else if (method == 6) {
        cli::emit_ktx2(append, makeDirectional(candidates, 1));
    } else if (method == 2) {
        cli::emit_ktx2(append, candidates.dual);
    } else {
        const auto mips = candidates.singleMips(method == 5   ? Choice::vmf
                                                : method == 4 ? Choice::box
                                                : method == 1 ? Choice::refine
                                                : method == 3 ? Choice::joint
                                                              : Choice::fit);
        cli::emit_ktx2(append, cli::SingleView{candidates.dual.base, mips});
    }
    return output.data();
} catch (const std::exception& e) {
    error = e.what();
    return nullptr;
}
API(compress) const char* compress(unsigned pair, unsigned feedback, unsigned angular) try {
    if (angular) {
        auto data = (angular == 1 ? bakeRadial : bakeDirectional)(source.pixels, source.width,
                                                                  source.height, 1);
        blocks = compressAngles(data, pair ? Layout::bc5_bc7 : Layout::bc7, 1);
    } else
        blocks =
            bakeCompressed(source.pixels, source.width, source.height,
                           {pair ? Layout::bc5_bc7 : Layout::bc7, 1, {}, feedback == 1, feedback == 2});
    source = {};
    report = "{" + cli::compressedFields(blocks) + "}";
    return report.c_str();
} catch (const std::exception& e) {
    error = e.what();
    return nullptr;
}

API(blockPlane) unsigned char* blockPlane(unsigned rough) try {
    output.clear();
    cli::emit_ktx2(
        [](std::span<const unsigned char> bytes) {
            output.insert(output.end(), bytes.begin(), bytes.end());
        },
        cli::BlockView{blocks, rough != 0});
    return output.data();
} catch (const std::exception& e) {
    error = e.what();
    return nullptr;
}
API(size) unsigned resultSize() {
    return unsigned(output.size());
}
API(message) const char* message() {
    return error.c_str();
}
