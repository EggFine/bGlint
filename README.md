# GlintBake

[中文](README.zh-CN.md) · [Benchmark](docs/benchmark.md) · [bEngine integration](docs/bengine.md) · [Project plan](docs/ROADMAP.md)

GlintBake bakes a tangent-space normal map and a roughness map together. It fits the shape of the GGX highlight at each mip level so a renderer can keep using one normal and one roughness value per texel.

**0.1.0 · CPU prototype** — C++23 library, PNG-to-KTX2 tool and a reproducible comparison against box filtering and a variance correction.

![Light sweeping across two synthetic surfaces. The fit follows the broad sand highlight but merges the two peaks of the grooved surface.](docs/highlights.svg)

Each column starts with 64 normals. Both sets have the same mean direction and mean-vector length. The reference averages reflected light. The other rows each use one filtered texel. The second column shows a limit of the representation. One isotropic lobe cannot reproduce two distinct highlights.

## Try it

Use CMake 3.24+, a C++23 toolchain with `std::ios::noreplace` (tested with GCC 14), and Python 3.9+ for CLI tests. The first CLI build downloads a pinned copy of [LodePNG](THIRD_PARTY.md). The core builds offline.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
./build/glintbake examples/normal.png examples/roughness.png -o sample.ktx2
./build/glintbake_bench
```

With a Visual Studio generator, use `build/Release/glintbake.exe` and `build/Release/glintbake_bench.exe`. The included 128 × 128 sample produces eight levels down to 1 × 1. Choose a fresh output name for each invocation.

### Texture contract

| Input or output | Layout |
| --- | --- |
| Normal | 8-bit PNG, RGB mapped to [−1, 1], tangent space, positive Z hemisphere. Use `--flip-y` to invert Y. |
| Roughness | Aligned 8-bit PNG of the same dimensions. Perceptual roughness in red by default. Use `--channel g` for a glTF metallic-roughness map. |
| Result | KTX2, uncompressed linear `VK_FORMAT_R8G8B8A8_UNORM`. RGB holds the normalized normal remapped to [0, 1]. A holds roughness. |

Treat both inputs as numeric data. The CLI does no color conversion or UV resampling. A byte value of 127 for Z is accepted as a quantized zero. The file stores only normal and roughness. Preserve other channels separately if importing a packed source. The loader must keep the supplied mip chain and disable alpha premultiplication.

```glsl
vec4 nr = texture(materialMap, uv);
vec3 normalTS = normalize(nr.rgb * 2.0 - 1.0);
float roughness = nr.a;
```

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

The [public header](include/glintbake/bake.hpp) takes aligned floating-point samples and returns a row-major chain including normalized level zero. An engine can pass those levels straight to its own compressor. The [bEngine test](tests/bengine.cpp) exercises that path through the real CPU codecs.

## Evidence and limits

[Reproduce the measurements](docs/benchmark.md) or inspect the [CSV](docs/response.csv). The tests cover synthetic materials and held-out angles. Performance, stability during camera motion, and perceptual quality in a shipping renderer remain open questions. CPU bake time grows with both input area and level count. No Vulkan runtime, GPU baker or editor plugin is required.
