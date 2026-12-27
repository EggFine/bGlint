# GlintBake

[中文](README.zh-CN.md) · [Filtering and evaluation (中文)](docs/adaptive.md) · [Dual layout (中文)](docs/dual.md) · [Benchmark](docs/benchmark.md) · [Roadmap](docs/ROADMAP.md)

GlintBake builds mipmaps for tangent-space normals and roughness together. It integrates the GGX reflection of the original texels, then fits a compact material for each footprint.

**0.4.0** adds per-texel roughness correction and automatic selection after trilinear sampling. Set `--method auto --max-layers 1` for a conventional one-layer shader. If your renderer also supports two GGX lobes, use `--method auto` and read `assessment.selected` in the JSON report. The default `fit` output layout is unchanged.

![Studio compares the reference and three material representations at a selected texel.](docs/studio-04.png)

## Try Studio

Open `GlintBake.html` in a recent desktop Chrome or Edge. If local files are restricted, run `python3 open_studio.py` in the extracted Studio folder. Choose a preset, adjust light angle, view or fractional LOD and click a texel to inspect its highlight. Toggle the texture budget, download the selected KTX2 or inspect any candidate and its JSON assessment. All processing is local. Input PNGs are limited to 32 MiB and 4,194,304 pixels each. Building from source requires the [web build step](docs/dual.md#studio-build).

## What changes in the renderer

| Method | Texture | Use case |
| --- | --- | --- |
| `fit` | RGBA8 | Baseline GGX fit at each mip footprint |
| `refine` | Same RGBA8 | Adjust roughness at LOD 1 and above to account for interpolation |
| `dual` | Two RGBA8 layers | Separate highlight peaks, twice the payload and two GGX evaluations |
| `auto --max-layers 1` | RGBA8 | Choose fit or refine per material |
| `auto` | One or two layers | Compare all three. Dispatch the shader using `layers` |

Refinement uses a single damped Gauss–Newton step with 24 lighting probes. Selection tests the quantized chains on 12 other directions, with pairs of shifted UVs and fractional LODs. Both assume periodic UVs. Assets with unrelated texture islands, clamp addressing or strongly anisotropic footprints need independent validation.

Across [112 CPU camera tracks on 28 materials](docs/cameras.csv), auto reduced mean highlight error by 5.38% relative to fit. It improved 84 tracks, tied 20 and regressed on 8. Three materials used two layers. Total file size rose by 10.71%. On 12 new materials alone the mean reduction was 4.69% with two regressions. The camera benchmark is independent of the selection probes. Full scenes and GPU cost remain unmeasured.

## Build the native tools

Use CMake 3.24+, a C++23 toolchain with `std::ios::noreplace` (tested with GCC 14), and Python 3.9+ for CLI tests. The first CLI build downloads a pinned copy of [LodePNG](THIRD_PARTY.md). The core builds offline.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
./build/glintbake examples/normal.png examples/roughness.png -o sample.ktx2
./build/glintbake examples/normal.png examples/roughness.png --method auto --max-layers 1 --json -o one.ktx2
./build/glintbake examples/normal.png examples/roughness.png --method auto --json -o selected.ktx2
./build/glintbake_bench --check
```

With a Visual Studio generator, use `build/Release/glintbake.exe` and `build/Release/glintbake_bench.exe`. The included 128 × 128 sample produces eight levels down to 1 × 1. Choose a fresh output name for each invocation.

### Texture contract

| Input or output | Layout |
| --- | --- |
| Normal | 8- or 16-bit PNG, RGB mapped to [−1, 1], tangent space, positive Z hemisphere. Use `--flip-y` to invert Y. |
| Roughness | Aligned 8- or 16-bit PNG of the same dimensions. Perceptual roughness in red by default. Use `--channel g` for a glTF metallic-roughness map. |
| Single-layer result | KTX2, uncompressed linear `VK_FORMAT_R8G8B8A8_UNORM`. RGB holds the normalized normal remapped to [0, 1]. A holds roughness. |
| `--method dual` | Two-layer linear RGBA8 KTX2 array. Each layer holds remapped normal XY, perceptual roughness and weight. |

Treat both inputs as numeric data. The CLI does no color conversion or UV resampling. The two input depths can differ. Z codes of 127 and 32767 are accepted as quantized zero at 8 and 16 bits. Preserve other channels separately if importing a packed source. The loader must keep the supplied mip chain and disable alpha premultiplication.

For the single-layer layout use

```glsl
vec4 nr = texture(materialMap, uv);
vec3 normalTS = normalize(nr.rgb * 2.0 - 1.0);
float roughness = nr.a;
```

For dual, use the supplied [GLSL](shaders/glintbake.glsl) or [HLSL](shaders/glintbake.hlsli) functions. Sample each layer separately, reconstruct positive Z and combine reflected light by weight. The two 8-bit weights sum to 255. The defaults `--min-improvement 0.10 --min-error-drop 0.005` suppress insignificant splits. The per-level errors from `--json` are diagnostics on fitting angles.

Use `--method fit` (default), `--method box`, or `--method vmf`. Set `--threads 1` to avoid nested parallelism in a build worker. The CLI accepts at most 67,108,864 pixels per input. Large bakes are CPU and memory intensive.

## Embed the library

An existing CMake project needs only `add_subdirectory(GlintBake)` and `target_link_libraries(your_target PRIVATE GlintBake::core)`. The CLI, tests and benchmark default to off as a subproject.

```cpp
#include <glintbake/bake.hpp>
#include <array>

int main() {
    const std::array pixels{
        glintbake::Texel{0.15f, 0.f, 1.f, 0.27f},
        glintbake::Texel{-0.15f, 0.f, 1.f, 0.27f},
    };
    const auto levels = glintbake::bake(pixels, 2, 1);
    return levels.back().pixels[0].roughness > 0.27f ? 0 : 1;
}
```

The [single-lobe API](include/glintbake/bake.hpp) returns normalized level zero and all filtered levels. The [two-lobe API](include/glintbake/dual.hpp) returns `DualChain::base` and `mips` starting at LOD 1. Call `packDual` on each filtered texel for the two RGBA8 values.

The [adaptive API](include/glintbake/adaptive.hpp) returns a shared base in `dual.base`, `fitMips` and `refinedMips` starting at LOD 1, the optional `dual.mips` and an `assessment`. Set `AdaptiveOptions::allowDual` to false to skip the two-layer candidate. Set `Options::method` to `Method::refine` to request just the corrected chain.

For an installed package run `cmake --install build --config Release --prefix /path/to/prefix`. Set `CMAKE_PREFIX_PATH` to that prefix in the [consumer](tests/consumer/CMakeLists.txt). Use `find_package(GlintBake 0.4 CONFIG REQUIRED)` and link `GlintBake::core`. `GlintBake_SHADER_DIR` points to the installed shader includes. To build the library offline set `-DGLINTBAKE_CLI=OFF`.

## Reproduce and inspect

- Run `python3 bench/results.py docs` for the [0.4 benchmark](bench/quality.py). Inspect [per-material decisions](docs/choices.csv) and [1K and 4K resource costs](docs/scale.csv). The [method and reproduction notes](docs/adaptive.md) cover independent validation, outliers and limitations.
- [Synthetic benchmark](docs/benchmark.md) covers 192 held-out lighting probes per surface.
- [0.3 standalone benchmark](bench/standalone.py) reads saved KTX2 files back and tests fractional LOD. [Timing and storage](docs/bakes.csv) cover one 1K bake per method and material. GPU timings and full scenes remain unmeasured.
- [Optional bEngine integration](docs/bengine.md) and [compressed-material results](docs/motion.md) document the earlier 0.2 work. That experiment uses a different shading convention and texture format.
