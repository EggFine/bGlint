#include <bglint/inspect.hpp>
#include <array>
#include <iostream>

int main() {
    // One small procedural tangent-space checker. No image codecs or GPU required.
    std::array<bglint::Texel, 64> input;
    for (unsigned i = 0; i < input.size(); ++i)
        input[i] = {(i % 2) ? .25f : -.25f, 0.f, 1.f, (i / 8) % 2 ? .24f : .55f};
    auto chain = bglint::bakeAdaptive(input, 8, 8);
    const auto radial = bglint::makeRadial(chain);
    const auto decision = bglint::inspect(chain, radial);
    const auto why = bglint::explain(decision);
    const auto single = chain.singleMips(radial.peak);
    if (why.accepted() != decision.radial || single.size() != 3 || radial.levels.size() != 4)
        return 1;
    // The single chain stores its base separately. Keep the matched decoder.
    std::cout << (decision.radial ? "glintRadial" : "glintSingle") << "  levels 4  risky "
              << decision.risky << "  worst probe " << why.worst << '\n';
}
