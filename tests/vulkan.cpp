#include <bglint/vulkan.hpp>
#include <cmath>
#include <iostream>
#include <stdexcept>
using namespace bglint;
void check(bool x) {
    if (!x)
        throw std::runtime_error("Vulkan parity check failed");
}
int main() try {
    VulkanBaker gpu;
    std::cout << gpu.device().name << std::endl;
    for (auto [w, h] : {std::pair{16u, 8u}, {1u, 256u}, {256u, 1u}, {1u, 1u}, {2048u, 1024u}}) {
        Level src{w, h, {}};
        for (unsigned i = 0; i < w * h; ++i)
            src.pixels.push_back(
                {float(int(i % 19) - 9) / 32, float(int(i % 17) - 8) / 16, 1, float(i % 91) / 91});
        for (auto mode : {ComputeMethod::box, ComputeMethod::vmf, ComputeMethod::hierarchical}) {
            if (w > 512 && mode == ComputeMethod::hierarchical)
                continue;
            auto gpuMips = gpu.bake(src, mode);
            const auto cpu =
                bake(src.pixels, w, h, {mode == ComputeMethod::vmf ? Method::vmf : Method::box});
            check(cpu.size() == gpuMips.size());
            for (std::size_t k = 0; k < cpu.size(); ++k) {
                check(cpu[k].pixels.size() == gpuMips[k].pixels.size());
                for (unsigned j = 0; j < cpu[k].pixels.size(); ++j) {
                    auto p = gpuMips[k].pixels[j];
                    check(std::isfinite(p.x + p.y + p.z) && p.roughness >= 0 && p.roughness <= 1);
                    if (mode != ComputeMethod::hierarchical) {
                        const auto x = packSingle(cpu[k].pixels[j]), y = packSingle(p);
                        for (int c = 0; c < 4; ++c)
                            check(std::abs(x[c] - y[c]) <= 1);
                    }
                }
            }
        }
    }
    bool rejected = false;
    try {
        (void)gpu.bake({3, 1, std::vector<Texel>(3)}, ComputeMethod::vmf);
    } catch (const std::invalid_argument&) {
        rejected = true;
    }
    check(rejected);
    std::vector<LightingProbe> probes;
    for (int i = 0; i < 1024; ++i) {
        auto code = [](int x) { return static_cast<std::uint8_t>(x); };
        probes.push_back({{{code(90 + i % 77), code(99 + i % 54), 235, code(i % 236 + 20)},
                           {code(i % 255), code(i * 7 % 255), 0, 255}},
                          {.3f, .1f, 1.f},
                          {float(i % 101 - 50) / 57, float(i % 93 - 46) / 63, 1.f}});
    }
    auto values = gpu.shade(probes);
    check(values.size() == probes.size());
    double peak = 0;
    for (std::size_t i = 0; i < probes.size(); ++i) {
        auto p = probes[i];
        const double error = std::abs(std::log1p(anisotropicResponse(p.material, p.view, p.light)) -
                                      std::log1p(double(values[i])));
        check(std::isfinite(error));
        peak = std::max(peak, error);
    }
    std::cout << probes.size() << " ellipse probes, max log difference " << peak << std::endl;
    check(peak < .0005);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
