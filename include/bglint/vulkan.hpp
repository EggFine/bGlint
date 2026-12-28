#pragma once
#include <bglint/anisotropic.hpp>
#include <cstdint>
#include <memory>
#include <string>
namespace bglint {
// Provided by the separate bGlint::vulkan target. No Vulkan headers required
// by clients. Reuse one baker per queue and serialize calls to that baker.
enum class ComputeMethod { box, vmf, hierarchical };
struct ComputeDevice {
    std::string name;
    unsigned index, vendor, driver;
    bool software;
};
struct ComputeStats {
    // Dispatch timestamps are optional and overlap the blocking host wait.
    double dispatchMs = 0, waitMs = 0;
    std::uint64_t storageBytes = 0, deviceLocalBytes = 0;
    unsigned submissions = 0;
    bool timestamps = false;
};
struct LightingProbe {
    AnisotropicTexel material;
    std::array<float, 3> view, light;
};
class VulkanBaker {
    struct Impl;
    std::unique_ptr<Impl> worker;

  public:
    explicit VulkanBaker(unsigned device = ~0u);
    ~VulkanBaker();
    [[nodiscard]] const ComputeDevice& device() const noexcept;
    [[nodiscard]] ComputeStats statistics() const noexcept;
    // Power-of-two dimensions through 8192. The hierarchical GGX mode
    // fits the four children, not the full-resolution CPU fit objective.
    [[nodiscard]] std::vector<Level> bake(Level base, ComputeMethod method);
    [[nodiscard]] std::vector<float> shade(std::span<const LightingProbe> probes);
};
} // namespace bglint
