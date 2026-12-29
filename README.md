# bGlint

[中文](README.zh-CN.md) · [Joint solver and evaluation (中文)](docs/joint.md) · [Dual layout (中文)](docs/dual.md) · [Benchmark](docs/benchmark.md) · [Roadmap](docs/ROADMAP.md) · [Rename guide](docs/rename.md)

bGlint builds mipmaps for tangent-space normals and roughness together. It integrates the GGX reflection of the original texels, then fits a compact material for each footprint.

**2.16.0** adds [read-only review planning and recovery](docs/v213/README.md). Use `--plan` to preview work and `--resume DIR` to save completed repeat measurements. Run the same command again after an interruption. Two 50-material projects reproduced all 500 historical decisions with 222 fresh measurements and 278 cache hits. Studio now separates [fixed-camera light sweeps](docs/v214/README.md) and links each result to its worst frame pair.

**The single-layer trial stopped at the development check.** The [new bake](docs/v215/README.md) exceeded a per-path limit on 4 of 288 tracks. Even the best safe whole-material choices reduced highlight error by only 0.0659% versus the conventional single, below the required 2.8475%. Defaults, layouts and strict checks are unchanged. Review project tracks and use `--single NAME` for a whole-material fallback. See [upgrade, rollback and local verification](docs/v216/README.md) and the [prior independent evaluation](docs/v211/README.md). Physical GPU and external usage evidence remain pending. The main license remains undecided.

The package ships an [offline C++23 SDK](docs/sdk.md), [batch baking with a verified cache](docs/batch.md), [UV island padding](docs/atlas.md), [block compression](docs/compression.md) and an [HDR lighting reference](docs/ibl.md). Download the Windows x64, Linux x86-64 or standalone Studio artifacts from a successful [GitHub Actions run](https://github.com/EggFine/bGlint/actions/workflows/ci.yml). Studio handles individual materials. Use the native tools for batch jobs, atlases and HDR integration.

The default remains `fit`. The **guarded** mode chooses either a standard single layer or radial encoding for a whole material. On [eight new materials and 80 camera paths](docs/v2/README.md), it reduced mean highlight error by 2.76% and motion error by 1.57% against 1.0 single-layer auto. The worst path increased by 0.113%. On the previous holdout, always choosing radial caused a 14.58% regression on one path. With guarded, the largest increase on that set was 0.042%. These are software WebGL results.

Try `build/bglint examples/normal.png examples/roughness.png --method guarded --json -o surface.ktx2`. Check `layout` in the JSON before binding the shader. Use `--method auto --max-layers 1` to stay on the conventional decoder.

[2.0 measurements and migration](docs/v2/README.md) · [Vulkan compute and WebGPU](docs/compute.md) · [Blender assets](docs/blender.md). Open **材质实测** in Studio for the measured data. **材质诊断与格式建议** checks 96 probe groups and can compare the two BC layouts on your material.

![Rocks Ground 01 under a moving light with the per-frame error heatmap](docs/v10/heat.png)

```sh
build/bglint examples/normal.png examples/roughness.png --method auto --max-layers 1 --json -o single.ktx2
python3 tools/bglint_batch.py examples/batch.json --cli build/bglint --out baked --cache .cache/bglint --jobs 2 --threads 2
```

## Try Studio

Open `bGlint.html` in a recent desktop Chrome or Edge. If local files are restricted, run `python3 open_studio.py` in the extracted Studio folder. Choose a preset, adjust light angle, view or fractional LOD and click a texel to inspect its highlight. Toggle the texture budget, download the selected KTX2 or inspect any candidate and its JSON assessment. All processing is local. Input PNGs are limited to 32 MiB and 4,194,304 pixels each. Building from source requires the [web build step](docs/dual.md#studio-build).

Try **石质地面** (Rocks Ground 01), wait for the local bake, then choose **3D 场景 → 斜视对比**. Then select **径向扫光** to sweep from 32° to −148° and scrub through per-frame error maps. Teal favors the right result and orange favors the left. **测量绘制耗时** times separate draws at 24 paired poses. Without a device timer it reports CPU time including a synchronous pixel read. The published runs used software WebGL. Physical GPU cost is still unverified. With Playwright and Chromium installed, run `python bench/measure_timing.py out/bGlint.html out/device.json` to collect the rock comparison with timer queries. This rejects known software renderers.

Choose **3D 场景** to compare a baseline with the selected material. To test a BC layout, compress it first. WebGL 2 needs BPTC for BC7 and RGTC for BC5. The left side always uses uncompressed data. **测量移动误差** compares both materials to a 64- or 256-sample reference over the same whole mesh. The split position only changes the preview.

Choose **着色器对比** to compare the original fit against a candidate with a draggable divider. This optional WebGL 2 view samples the actual KTX2 levels using the shipped GLSL. **校验右侧** checks 1,024 shader readbacks against the CPU sampler. The footer link **0.5 实测存档** opens the archived 0.5 camera results with a 0.4 baseline option. The main preview and exports also work with WebGL disabled.

## What changes in the renderer

| Method | Texture | Use case |
| --- | --- | --- |
| `fit` | RGBA8 | Baseline GGX fit at each mip footprint |
| `refine` | Same RGBA8 | Adjust roughness at LOD 1 and above to account for interpolation |
| `joint` | Same RGBA8 | Jointly correct normal and roughness, with a 3° cap per texel relative to fit |
| `radial` | One RGBA8 layer with a dedicated shader | Experimental tail correction stored in the normal length |
| `directional` | One RGBA8 layer with a dedicated shader | Blend two roughness values using N·H and evaluate GGX once |
| `dual` | Two RGBA8 layers | Separate highlight peaks, twice the payload and two GGX evaluations |
| `auto --max-layers 1` | RGBA8 | Choose box, vMF, fit, refine or joint per material |
| `auto` | One or two layers | Compare all six. Dispatch the shader using `layers` |

Refinement uses a single damped Gauss–Newton step with 24 lighting probes. Guarded selection tests the quantized chains on 24 directions, with pairs of shifted UVs and fractional LODs. Both assume periodic UVs. Assets with unrelated texture islands, clamp addressing or strongly anisotropic footprints need independent validation.

For 0.5, across [160 CPU camera tracks on 40 materials](docs/v05/cameras.csv), automatic selection reduced mean highlight error by 9.33% and mean frame-to-frame residual error by 5.80% relative to fit. It improved 145 tracks, tied 12 and regressed on 3. Three materials used two layers. Total file size rose by 7.50%. With a one-layer limit, the mean highlight reduction was 7.31% at unchanged size. On the 28 materials shared with 0.4, the corresponding highlight gain for unrestricted auto rose from 5.38% to 7.84%. The 12 new materials were held out. The [0.8 mesh measurements](docs/scene.md) use a different reference and software WebGL. Hardware GPU costs are still unknown.

## Build the native tools

Use CMake 3.24+, a C++23 toolchain with `std::ios::noreplace` (tested with GCC 14), and Python 3.9+ for CLI tests. The first CLI build downloads a pinned copy of [LodePNG](THIRD_PARTY.md). The core builds offline.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
./build/bglint examples/normal.png examples/roughness.png -o sample.ktx2
./build/bglint examples/normal.png examples/roughness.png --method auto --max-layers 1 --json -o one.ktx2
./build/bglint examples/normal.png examples/roughness.png --method auto --json -o selected.ktx2
./build/bglint_bench --check
```

With a Visual Studio generator, use `build/Release/bglint.exe` and `build/Release/bglint_bench.exe`. The included 128 × 128 sample produces eight levels down to 1 × 1. Choose a fresh output name for each invocation.

### Texture contract

| Input or output | Layout |
| --- | --- |
| Normal | 8- or 16-bit PNG, RGB mapped to [−1, 1], tangent space, positive Z hemisphere. Use `--flip-y` to invert Y. |
| Roughness | Aligned 8- or 16-bit PNG of the same dimensions. Perceptual roughness in red by default. Use `--channel g` for a glTF metallic-roughness map. |
| `--method radial` | Experimental RGBA8. Use glintRadial with intact RGB length. |
| `--address clamp` | Clamp to edge, uncompressed fit, box or vmf only. |
| `--islands labels.png --padding 1` | Bake isolated UV charts and honor max_lod. |
| `--method directional` | Linear RGBA8. RG holds normal XY, B off-peak roughness, A near-peak roughness. Reconstruct positive Z after filtering. |
| Conventional single-layer result | KTX2, uncompressed linear `VK_FORMAT_R8G8B8A8_UNORM`. RGB holds the normalized normal remapped to [0, 1]. A holds roughness. |
| `--method guarded --json` | Single layer. Dispatch to glintRadial or glintSingle according to layout. |
| `--method ellipse` | Two RGBA8 layers. Use glintEllipse for anisotropic GGX. |
| `--method auto --format bc7 --perceptual` | Check proposed block edits after filtering and decoding. Also available for bc5-bc7. |
| `--islands charts.png --atlas-taps 8` | Require four texels of padding per side for the bounded glintAtlasLod filter. |
| `--method dual` | Two-layer linear RGBA8 KTX2 array. Each layer holds remapped normal XY, perceptual roughness and weight. |

Treat both inputs as numeric data. The CLI does no color conversion or UV resampling. The two input depths can differ. Z codes of 127 and 32767 are accepted as quantized zero at 8 and 16 bits. Preserve other channels separately if importing a packed source. The loader must keep the supplied mip chain and disable alpha premultiplication.

For the conventional RGB normal and alpha roughness layout use

```glsl
vec4 nr = texture(materialMap, uv);
vec3 normalTS = normalize(nr.rgb * 2.0 - 1.0);
float roughness = nr.a;
```

For angular BC5 + BC7, use `glintDirectionalPair` or `glintRadialPair`. Angular BC7 uses the corresponding single-texture angular shader. For the ordinary paired layout, sample `glintPair` or `glintPairLod` with matching BC5 and BC7 textures. Reconstruct Z after filtering normal XY. For the packed BC7 layout use the single-layer path. The shader includes expose `glintSingle` and `glintSpecular`, plus `glintSingleLod` and `glintSpecularLod` for explicit LOD. For dual, use the supplied [GLSL](shaders/bglint.glsl) or [HLSL](shaders/bglint.hlsli) functions. Sample each layer separately, reconstruct positive Z and combine reflected light by weight. The two 8-bit weights sum to 255. The defaults `--min-improvement 0.10 --min-error-drop 0.005` suppress insignificant splits. The per-level errors from `--json` are diagnostics on fitting angles.

Additional baselines include `--method box` and `--method vmf`. Set `--threads 1` to avoid nested parallelism in a build worker. The CLI accepts at most 67,108,864 pixels per input. Large bakes are CPU and memory intensive.

## Embed the library

An existing CMake project needs only `add_subdirectory(bGlint)` and `target_link_libraries(your_target PRIVATE bGlint::core)`. The CLI, tests and benchmark default to off as a subproject.

```cpp
#include <bglint/bake.hpp>
#include <array>

int main() {
    const std::array pixels{
        bglint::Texel{0.15f, 0.f, 1.f, 0.27f},
        bglint::Texel{-0.15f, 0.f, 1.f, 0.27f},
    };
    const auto levels = bglint::bake(pixels, 2, 1);
    return levels.back().pixels[0].roughness > 0.27f ? 0 : 1;
}
```

The [single-lobe API](include/bglint/bake.hpp) returns normalized level zero and all filtered levels. The [two-lobe API](include/bglint/dual.hpp) returns `DualChain::base` and `mips` starting at LOD 1. Call `packDual` on each filtered texel for the two RGBA8 values.

The [adaptive API](include/bglint/adaptive.hpp) returns a shared base in `dual.base`, `boxMips`, `vmfMips`, `fitMips`, `refinedMips` and `jointMips` starting at LOD 1, the optional `dual.mips` and an `assessment`. Set `AdaptiveOptions::allowDual` to false to skip the two-layer candidate. Set `AdaptiveOptions::allowJoint` to false to skip joint correction. Retrieve a single-layer tail with `chain.singleMips(chain.assessment.single)` or request a single method directly via `Options::method`.

For an installed package run `cmake --install build --config Release --prefix /path/to/prefix`. Set `CMAKE_PREFIX_PATH` to that prefix in the [consumer](tests/consumer/CMakeLists.txt). Use `find_package(bGlint 2.0 CONFIG REQUIRED)` and link `bGlint::core`. `bGlint_SHADER_DIR` points to the installed shader includes. To build the library offline set `-DBGLINT_CLI=OFF`.

## Reproduce and inspect

- Run `python3 bench/directional_report.py docs/v09 --legacy docs/v08/scene.csv` to check 132 recorded comparisons and the 0.8 baselines. The [C++ API](include/bglint/directional.hpp) can pack an existing guarded adaptive chain.
- Run `python3 bench/scene_report.py docs/v08/scene.csv` for the WebGL mesh checks. See [the reproduction notes](docs/scene.md) for the offline browser tests.
- Run `python3 bench/results.py docs/v05 --previous docs` for the [0.5 benchmark](bench/quality.py). Inspect [per-material decisions](docs/v05/choices.csv) and [1K and 4K resource costs](docs/v05/scale.csv). The [method and reproduction notes](docs/joint.md) cover independent validation, outliers and limitations.
- [Synthetic benchmark](docs/benchmark.md) covers 192 held-out lighting probes per surface.
- [0.3 standalone benchmark](bench/standalone.py) reads saved KTX2 files back and tests fractional LOD. [Timing and storage](docs/bakes.csv) cover one 1K bake per method and material. This older test used a CPU sampler.
- [Optional bEngine integration](docs/bengine.md) and [compressed-material results](docs/motion.md) document the earlier 0.2 work. That experiment uses a different shading convention and texture format.

## Earlier releases

**0.9.0** adds [directional roughness for grazing views](docs/directional.md). One RGBA8 lookup carries normal XY and two roughness values. Use the matching `glintDirectional` shader for direct lights. The mode improved all six 0.8 failure cases and all 16 corresponding cases on eight additional materials. Across 66 standard camera tracks it improved 41 and regressed on 25 versus the single-layer automatic choice. The feature remains opt-in.

![Rocks Ground 01 on the tilted plane, with both methods measured over the same pixels.](docs/v09/rocks.png)

```sh
./build/bglint examples/rocks_ground_01_nor_gl.png examples/rocks_ground_01_Rough.png --method directional -o rock.ktx2 --json
```

**0.8.0** brings [3D comparisons](docs/scene.md) to the offline Studio. Inspect the actual KTX2 mip chains on an indexed water bottle, a ring or a plane seen at a shallow angle. Drag to rotate or run a 12-frame direct-light measurement and export JSON. The preview supports a studio-light approximation, anisotropic sampling and temporal anti-aliasing. A camera can expose regressions even when a material passes the automatic selector.

**0.7.0** adds CPU block encoding and [selection after BC5 / BC7 compression](docs/compression.md). Studio includes the same compressor under **GPU 块压缩**. Both layouts are linear, single-layer KTX2. Use fresh paths for both files of a pair.

```sh
./build/bglint examples/normal.png examples/roughness.png --method auto --format bc7 -o material.ktx2 --json
./build/bglint examples/normal.png examples/roughness.png --method auto --format bc5-bc7 -o normal.ktx2 --roughness-output roughness.ktx2 --json
```

**0.6.0** screens candidates against vMF on 24 directions, including grazing angles. Automatic selection now also considers area averaging. See the [52-material evaluation](docs/guard.md). Use `--method auto --legacy` to recover the 0.5 policy.

**0.5.0** adds `joint`, a single-layer solve for both normal direction and roughness. It accounts for trilinear interpolation and compares quantized corrections. Try `--method auto --max-layers 1` in a conventional one-layer pipeline. If the renderer supports two GGX lobes, use `--method auto` and dispatch on `layers` in the JSON report. The default method stays `fit`. Use `--method auto --no-joint` for the 0.4 candidate set.
