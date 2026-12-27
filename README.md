# GlintBake

[中文](README.zh-CN.md) · [Studio and dual format (中文)](docs/dual.md) · [Benchmark](docs/benchmark.md) · [Roadmap](docs/ROADMAP.md)

GlintBake builds mipmaps for tangent-space normals and roughness together. It integrates the GGX reflection of the original texels, then fits a compact material for each footprint.

**0.3.0** adds an offline WebAssembly studio and an optional two-lobe texture for grooves or mixtures of glossy and rough surfaces. The default `fit` still produces one normal and one roughness value per texel.

![Studio shows a reference, fitted lobes and a light sweep at the selected texel.](docs/studio.png)

## Try Studio

Open the bundled `GlintBake.html` in a recent desktop Chrome or Edge. If local files are restricted, run `python3 open_studio.py` in the extracted Studio folder. Everything runs locally. Choose a preset, adjust LOD and light angle, then click a texel to inspect its highlight. Drop an aligned PNG pair to bake and download both KTX2 files. Each PNG can be up to 32 MiB and 4,194,304 pixels. Building from source requires the [web build step](docs/dual.md#studio-build). The template in `web/` lacks the embedded assets.

## When to use two lobes

![Two normal distributions with the same mean vector. The last row preserves both peaks on twin slopes.](docs/highlights.svg)

The left surface scatters normals like sand. The right has two alternating slopes. Each reference averages light from 64 texels. A single lobe merges the two peaks on the right. The two-lobe result costs twice the texture payload and two GGX evaluations.

Across [48 CPU camera tracks on 16 materials](docs/standalone.csv), dual reduced mean highlight error by 10.94% relative to fit. It improved 31 tracks and regressed on 17. The median per-track reduction was 0.79%. Removing one wood table reduced the mean gain to 4.81%. Check a material under several light angles before adopting the extra cost.

## Build the native tools

Use CMake 3.24+, a C++23 toolchain with `std::ios::noreplace` (tested with GCC 14), and Python 3.9+ for CLI tests. The first CLI build downloads a pinned copy of [LodePNG](THIRD_PARTY.md). The core builds offline.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
./build/glintbake examples/normal.png examples/roughness.png -o sample.ktx2
./build/glintbake examples/normal.png examples/roughness.png --method dual --json -o pair.ktx2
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

For an installed package run `cmake --install build --config Release --prefix /path/to/prefix`. Set `CMAKE_PREFIX_PATH` to that prefix in the [consumer](tests/consumer/CMakeLists.txt). Use `find_package(GlintBake 0.3 CONFIG REQUIRED)` and link `GlintBake::core`. `GlintBake_SHADER_DIR` points to the installed shader includes. To build the library offline set `-DGLINTBAKE_CLI=OFF`.

## Reproduce and inspect

- [Synthetic benchmark](docs/benchmark.md) covers 192 held-out lighting probes per surface.
- [Standalone benchmark](bench/standalone.py) reads saved KTX2 files back and tests fractional LOD. [Timing and storage](docs/bakes.csv) cover one 1K bake per method and material. GPU timings and full scenes remain unmeasured.
- [Optional bEngine integration](docs/bengine.md) and [compressed-material results](docs/motion.md) document the earlier 0.2 work. That experiment uses a different shading convention and texture format.
