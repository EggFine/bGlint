#include "ktx2.hpp"
#include "png.hpp"
#include <bglint/vulkan.hpp>
#include <charconv>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <lodepng.h>
using namespace bglint;
int main(int argc, char** argv) try {
    if (argc == 2 && std::string_view(argv[1]) == "--version") {
        std::cout << BGLINT_VERSION << '\n';
        return 0;
    }
    if (argc != 5 && argc != 6) {
        std::cerr << "Usage: bglint_vk normal.png roughness.png output.ktx2 box|vmf|hierarchical "
                     "[device_index]\n";
        return argc == 2 && std::string_view(argv[1]) == "--help" ? 0 : 1;
    }
    unsigned index = ~0u;
    if (argc == 6) {
        const auto last = argv[5] + std::string_view(argv[5]).size();
        auto [p, ec] = std::from_chars(argv[5], last, index);
        if (p != last || ec != std::errc{} || index == ~0u)
            throw std::invalid_argument("Invalid device index");
    }
    const std::string_view method = argv[4];
    if (method != "box" && method != "vmf" && method != "hierarchical")
        throw std::invalid_argument("Unknown compute method");
    auto load = [](const char* f) {
        std::vector<unsigned char> data;
        if (lodepng::load_file(data, f))
            throw std::runtime_error("Cannot open PNG");
        return data;
    };
    auto input = cli::decode(load(argv[1]), load(argv[2]), 0, false);
    VulkanBaker gpu(index);
    const auto start = std::chrono::steady_clock::now();
    const auto chain = gpu.bake(std::move(input), method == "box"   ? ComputeMethod::box
                                                  : method == "vmf" ? ComputeMethod::vmf
                                                                    : ComputeMethod::hierarchical);
    const auto ms =
        std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
    cli::write_ktx2(argv[3], chain);
    const auto& d = gpu.device();
    const auto stats = gpu.statistics();
    std::cout << R"({"schema":1,"backend":"vulkan","name":)" << std::quoted(d.name) << R"(,"software":)"
              << std::boolalpha << d.software << R"(,"driver":)" << d.driver << R"(,"vendor":)"
              << d.vendor << R"(,"device":)" << d.index << R"(,"method":")" << method << R"(","width":)"
              << chain.front().width << R"(,"height":)" << chain.front().height << R"(,"levels":)"
              << chain.size() << R"(,"host_bake_ms":)" << ms << R"(,"dispatch_ms":)";
    if (stats.timestamps && stats.submissions)
        std::cout << stats.dispatchMs;
    else
        std::cout << "null";
    std::cout << R"(,"wait_ms":)" << stats.waitMs << R"(,"submissions":)" << stats.submissions
              << R"(,"storage_bytes":)" << stats.storageBytes << R"(,"device_local_bytes":)"
              << stats.deviceLocalBytes << "}\n";
} catch (const std::exception& e) {
    std::cerr << "bglint_vk: " << e.what() << '\n';
    return 1;
}
