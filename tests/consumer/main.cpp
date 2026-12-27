#include <glintbake/dual.hpp>
int main() {
    const std::array source{glintbake::Texel{.14f, 0, 1, .27f}, glintbake::Texel{-.14f, 0, 1, .27f}};
    const auto chain = glintbake::bakeDual(source, 2, 1);
    return chain.mips.back().pixels.front().split() ? 0 : 1;
}
