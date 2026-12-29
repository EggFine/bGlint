// Offline study tool. Never installed and never used for production selection.
#include "ktx2.hpp"
#include "png.hpp"
#include "sweep_trial.hpp"
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {
std::vector<unsigned char> read(const char* path) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file || file.tellg() <= 0)
        throw std::runtime_error("Unreadable input");
    std::vector<unsigned char> data(static_cast<std::size_t>(file.tellg()));
    file.seekg(0);
    if (!file.read(reinterpret_cast<char*>(data.data()), static_cast<std::streamsize>(data.size())))
        throw std::runtime_error("Short PNG read");
    return data;
}
} // namespace

int main(int argc, char** argv) try {
    using namespace bglint;
    if (argc != 6)
        throw std::invalid_argument(
            "Expected joint|zero|angular normal.png roughness.png threads new.ktx2");
    const std::string_view mode = argv[1];
    if (mode != "joint" && mode != "zero" && mode != "angular")
        throw std::invalid_argument("Unknown study arm");
    if (std::filesystem::exists(argv[5]))
        throw std::invalid_argument("Choose a new output");
    const auto threads = static_cast<unsigned>(std::stoul(argv[4]));
    if (threads < 1 || threads > 4)
        throw std::invalid_argument("Use 1 to 4 threads");
    auto input = cli::decode(read(argv[2]), read(argv[3]), 0, false);
    auto levels = bakeOwned(std::move(input), {mode == "joint" ? Method::joint : Method::fit, threads});
    if (mode != "joint") {
        auto tail = std::span(levels).subspan(1);
        const detail::Packed packed(levels.front(), tail);
        detail::trial::apply(packed, tail, threads, mode == "angular");
    }
    cli::write_ktx2(argv[5], std::span<const Level>(levels));
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
