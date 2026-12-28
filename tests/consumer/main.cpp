#ifdef CHECK_VULKAN
#include <bglint/vulkan.hpp>
#endif
#include <bglint/anisotropic.hpp>
#include <bglint/atlas.hpp>
#include <bglint/compress.hpp>
#include <bglint/directional.hpp>
#include <bglint/ibl.hpp>
#include <bglint/inspect.hpp>
#include <bglint/version.hpp>
#include <utility>
int main() {
    const std::array source{bglint::Texel{.14f, 0, 1, .27f}, bglint::Texel{-.14f, 0, 1, .27f}};
    static_assert(bglint::versionMajor == 2);
#ifdef CHECK_VULKAN
    bglint::VulkanBaker baker;
    if (baker.bake({2, 1, {source.begin(), source.end()}}, bglint::ComputeMethod::vmf).size() != 2)
        return 1;
#endif
    bglint::Level image{2, 1, {source.begin(), source.end()}};
    if (bglint::bakeOwned(std::move(image)).size() != 2)
        return 1;
    constexpr std::array<std::uint16_t, 2> labels{1, 2};
    const auto atlas = bglint::bakeAtlas(source, labels, 2, 1, {bglint::Method::fit, 0});
    if (atlas.stop != bglint::AtlasStop::mixedFootprint || atlas.levels.size() != 1)
        return 1;
    constexpr std::array<bglint::Float3, 1> white{{{1.f, 1.f, 1.f}}};
    const bglint::Environment env(white, 1, 1);
    if (!(env.specular(source.front(), {0, 0, 1}, .9f, 64)[0] > 0))
        return 1;
    const auto chain = bglint::bakeAdaptive(source, 2, 1);
    if (chain.singleMips(bglint::Choice::joint).size() != 1)
        return 1;
    if (bglint::makeRadial(chain).layout != bglint::DirectionalLayout::radial)
        return 1;
    const auto audit = bglint::inspect(chain, bglint::makeRadial(chain));
    if (audit.probes.size() != 96 || bglint::atlasPadding(16) != 8 ||
        bglint::bakeAnisotropic(source, 2, 1).size() != 2)
        return 1;
    if (bglint::makeDirectional(chain).levels.size() != 2)
        return 1;
    return chain.dual.mips.back().pixels.front().split() && chain.assessment.directions > 0 ? 0 : 1;
}
