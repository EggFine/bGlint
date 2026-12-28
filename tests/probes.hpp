#pragma once
#include <bglint/vulkan.hpp>
inline std::vector<bglint::LightingProbe> lightingProbes() {
    using namespace bglint;
    std::vector<LightingProbe> probes;
    for (int i = 0; i < 1024; ++i) {
        auto code = [](int x) { return static_cast<std::uint8_t>(x); };
        probes.push_back({{{code(90 + i % 77), code(99 + i % 54), 235, code(i % 236 + 20)},
                           {code(i % 255), code(i * 7 % 255), 0, 255}},
                          {.3f, .1f, 1.f},
                          {float(i % 101 - 50) / 57, float(i % 93 - 46) / 63, 1.f}});
    }
    return probes;
}
