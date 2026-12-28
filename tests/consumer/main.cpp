#include <bglint/directional.hpp>
int main() {
    const std::array source{bglint::Texel{.14f, 0, 1, .27f}, bglint::Texel{-.14f, 0, 1, .27f}};
    const auto chain = bglint::bakeAdaptive(source, 2, 1);
    if (chain.singleMips(bglint::Choice::joint).size() != 1)
        return 1;
    if (bglint::makeRadial(chain).layout != bglint::DirectionalLayout::radial)
        return 1;
    if (bglint::makeDirectional(chain).levels.size() != 2)
        return 1;
    return chain.dual.mips.back().pixels.front().split() && chain.assessment.directions > 0 ? 0 : 1;
}
