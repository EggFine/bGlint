// One WebAssembly reactor per job. All buffers live until the worker exits.
#include "ktx2.hpp"
#include "png.hpp"
#include <stdexcept>
#include <string>

namespace {
using namespace glintbake;
using Buffer = std::vector<unsigned char>;
Buffer normal, roughness, output;
Level source{};
std::string error;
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

API(bake) unsigned char* run(unsigned method, float minImprovement, float minDrop) try {
    if (source.pixels.empty() || method > 3)
        throw std::invalid_argument("Invalid job");
    output.clear();
    const auto append = [](std::span<const unsigned char> bytes) {
        output.insert(output.end(), bytes.begin(), bytes.end());
    };
    const auto w = source.width, h = source.height;
    if (method == 3) {
        const auto chain = bakeDual(source.pixels, w, h, {1, minImprovement, minDrop});
        cli::emit_ktx2(append, chain);
    } else {
        const auto levels = bake(source.pixels, w, h, {Method(method), 1});
        cli::emit_ktx2(append, levels);
    }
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
