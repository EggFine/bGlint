#include "probe.hpp"
#include <bglint/adaptive.hpp>
#include <iostream>
#include <stdexcept>
namespace {
using namespace bglint;
void check(bool condition, const char* msg) {
    if (!condition)
        throw std::runtime_error(msg);
}
bool close(double x, double y, double epsilon = 1e-10) {
    return std::abs(x - y) <= epsilon * (1 + std::abs(y));
}
void periodic() {
    using namespace detail;
    // Integrate x + 2*y over a box centered on both seams.
    const auto plane = [](double x0, double y0, double x1, double y1) {
        return (.5 * (x0 + x1) + y0 + y1) * (x1 - x0) * (y1 - y0);
    };
    check(close(average({7, 3, 0}, 0, 0, 1.7, plane), 6.5), "Periodic integral missed a seam");
    check(close(average({7, 1, 0}, .25, .85, 2., plane), 2.75),
          "Collapsed axis integrated incorrectly");
    check(close(average({3, 5, 0}, .99, .1, 12., plane), 6.5), "Footprint larger than tile");
    Level base{2, 1, {{0, 0, 1, 0}, {0, 0, 1, 1}}};
    Level end{1, 1, {{0, 0, 1, 0}}};
    Packed p(base, std::span(&end, 1));
    auto get = [&](double u, double lod) {
        Filter f(p.levels[0], p.levels[1], lod, u, 0.);
        return sample(p, f).alpha;
    };
    check(close(get(0, .25), 255 * .375), "Wrong wrapped, trilinear weight");
    check(close(get(0, .33), get(1, .33)), "Left/right edges differ");
    check(close(get(.25, 0), 0.) && close(get(.75, 0), 255.), "Half-texel shift");
    Sample grazing{{255, 255, 0}, 0};
    check(close(grazing.normalXY().length(), 1.) && grazing.normalXY().z == 0.,
          "Quantized XY outside unit circle");
}
void derivative() {
    using namespace detail;
    // Independent central differences of the *loss* check the adjoint's sign,
    // scale, masking term and log derivative away from the roughness clamp.
    for (auto ray : {Light(0, 0, 0), Light(61, -38, 14), Light(42, 28, 138)}) {
        for (double r : {.085, .19, .47, .93}) {
            Sample s{{145, 115, 253}, r * 255};
            auto logL = [&](double q) { return std::log1p(ray.response(s.normalRGB(), q)); };
            const double ref = .65, e = 1e-6;
            double slope = (logL(r + e) - logL(r - e)) / (2 * e);
            const auto step = correction(s, ray, ref);
            check(close(step.numerator, slope * (std::log1p(ref) - logL(r)), 1e-6) &&
                      close(step.denominator, slope * slope, 1e-6),
                  "Incorrect GGX derivative");
        }
    }
}
void consistent(unsigned w, unsigned h) {
    std::vector<Texel> src;
    for (unsigned i = 0; i < w * h; ++i)
        src.push_back({float(int(i % 13) - 6) * .064f, float(int(i % 7) - 3) * .02f,
                       i % 17 == 0 ? .0001f : .98f, float((i * 5) % 23) / 22});
    const auto fit = bake(src, w, h);
    const auto refined = bake(src, w, h, {Method::refine, 1});
    const auto dual = bakeDual(src, w, h, {2});
    const auto rich = bakeAdaptive(src, w, h, {{4}, true});
    const auto lean = bakeAdaptive(src, w, h, {{2}, false});
    check(lean.dual.mips.empty() && !lean.assessment.testedDual && rich.assessment.testedDual,
          "Dual budget ignored");
    check(lean.assessment.selected == rich.assessment.single &&
              lean.assessment.selected != Choice::dual,
          "One-layer choice depends on the two-layer candidate");
    check(lean.assessment.refined.highlight == rich.assessment.refined.highlight &&
              lean.assessment.refined.motion == rich.assessment.refined.motion,
          "Worker count affected scores");
    check(rich.fitMips.size() == fit.size() - 1 && rich.refinedMips.size() == fit.size() - 1,
          "LOD count incorrect");
    bool changed = false;
    for (std::size_t i = 0; i < fit.size(); ++i)
        for (std::size_t j = 0; j < fit[i].pixels.size(); ++j) {
            const auto orig = packSingle(fit[i].pixels[j]);
            const auto result = packSingle(refined[i].pixels[j]);
            if (i == 0) {
                check(orig == result && orig == packSingle(rich.dual.base.pixels[j]), "Base changed");
                continue;
            }
            check(orig == packSingle(rich.fitMips.at(i - 1).pixels.at(j)), "Shared fit differs");
            check(result == packSingle(rich.refinedMips.at(i - 1).pixels.at(j)) &&
                      result == packSingle(lean.refinedMips.at(i - 1).pixels.at(j)),
                  "Refine is not reproducible");
            check(packDual(rich.dual.mips.at(i - 1).pixels.at(j)) ==
                      packDual(dual.mips.at(i - 1).pixels.at(j)),
                  "Shared dual differs");
            check(std::equal(orig.begin(), orig.begin() + 3, result.begin()) &&
                      std::abs(int(orig[3]) - result[3]) <= 16,
                  "Refinement changed normal or exceeded trust region");
            changed |= orig[3] != result[3];
        }
    if (w * h > 1000)
        check(changed, "Correction did nothing");
}
void guardPolicy() {
    using namespace detail;
    const Level level{1, 1, {Texel{}}};
    const Packed packed(level, {});
    // The lowest average can hide a catastrophic directional regression.
    const auto choose = [&](double box, double joint) {
        return assess(packed, true, true, true, [&](const Light& ray, double, double, double) {
            const bool grazing = ray.v.z < .25;
            return Errors{.09, .08, joint, grazing ? .2 : .01, box, .1};
        });
    };
    auto a = choose(.07, .06);
    check(a.baseline == Choice::vmf && a.selected == Choice::joint && a.dual.regressions &&
              a.dual.worstIncrease > .09 && a.dual.worstDirection > 12,
          "Directional outlier passed");
    check(choose(.02, .03).selected == Choice::box, "Box never wins");
    check(choose(.09, .1).selected == Choice::refine, "Ranked an unsafe candidate");
    const auto mixed = bakeAdaptive(level.pixels, 1, 1);
    check(mixed.assessment.guarded && mixed.assessment.directions == 24 &&
              mixed.singleMips(Choice::box).empty() && mixed.singleMips(Choice::vmf).empty(),
          "Guarded 1x1 contract changed");
}
void choices() {
    const std::vector<Texel> flat(65, Texel{0, 0, 1, .44f});
    const auto fixed = bakeAdaptive(flat, 13, 5);
    check(fixed.assessment.selected == Choice::vmf, "Flat material paid for a second layer");
    for (auto& l : fixed.refinedMips)
        for (auto p : l.pixels)
            check(p.roughness == .44f, "Flat material changed");
    const auto tiny = bakeAdaptive(std::span(flat).first(1), 1, 1);
    check(tiny.assessment.selected == Choice::vmf && tiny.fitMips.empty(), "Invalid 1x1");
    std::vector<Texel> mixed;
    for (unsigned j = 0; j < 32; ++j)
        for (unsigned i = 0; i < 32; ++i)
            mixed.push_back({0, 0, 1, (i + j) % 2 ? .62f : .18f});
    // On a flat checker the two-lobe average improves, but it regresses
    // on two directions. A curved checker has no such outlier.
    const auto guard = bakeAdaptive(mixed, 32, 32, {{}, true, true, false}).assessment;
    check(guard.dual.highlight < guard.fit.highlight && guard.dual.motion < guard.fit.motion &&
              guard.dual.regressions > 0 && guard.selected == Choice::fit,
          "Directional guard bypassed");
    for (std::size_t i = 0; i < mixed.size(); ++i) {
        mixed[i].x = .32f * (float(i % 32) - 15.5f) / 16;
        mixed[i].y = .28f * (float(i / 32) - 15.5f) / 16;
    }
    const auto rich = bakeAdaptive(mixed, 32, 32, {{}, true, true, false});
    check(rich.assessment.selected == Choice::dual && rich.assessment.dual.regressions == 0,
          "Clear gloss mixture was not selected");
}
} // namespace
int main() try {
    periodic();
    derivative();
    consistent(65, 67);
    consistent(1, 19);
    consistent(17, 1);
    guardPolicy();
    choices();
    std::cout << "Adaptive checks passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
