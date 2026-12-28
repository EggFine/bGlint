#include <glintbake/adaptive.hpp>
int main() {
    const std::array source{glintbake::Texel{.14f, 0, 1, .27f}, glintbake::Texel{-.14f, 0, 1, .27f}};
    const auto chain = glintbake::bakeAdaptive(source, 2, 1);
    if (chain.singleMips(glintbake::Choice::joint).size() != 1)
        return 1;
    return chain.dual.mips.back().pixels.front().split() && chain.assessment.directions > 0 ? 0 : 1;
}
