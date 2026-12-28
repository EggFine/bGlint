# Third-party software

The optional CLI uses the PNG decoder from [LodePNG](https://github.com/lvandeve/lodepng/tree/e0ef5da96da641549292b5087f085d358c62f3bf). Its source is fetched by CMake. The notice below is from the pinned header.

```text
LodePNG version 20261207

Copyright (c) 2005-2026 Lode Vandevenne

This software is provided 'as-is', without any express or implied
warranty. In no event will the authors be held liable for any damages
arising from the use of this software.

Permission is granted to anyone to use this software for any purpose,
including commercial applications, and to alter it and redistribute it
freely, subject to the following restrictions:

    1. The origin of this software must not be misrepresented; you must not
    claim that you wrote the original software. If you use this software
    in a product, an acknowledgment in the product documentation would be
    appreciated but is not required.

    2. Altered source versions must be plainly marked as such, and must not be
    misrepresented as being the original software.

    3. This notice may not be removed or altered from any source
    distribution.
```

The optional bEngine interoperability test uses a user-supplied checkout of [bEngine](https://github.com/EggFine/bEngine) and [GLM](https://github.com/g-truc/glm). Their source and compiled code are excluded from the standard CLI and core. Check the [bEngine license](https://github.com/EggFine/bEngine/blob/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6/LICENSE) before distributing a combined executable.

The optional glTF test compiles the local engine loader with GLM, stb_image, cgltf and meshoptimizer. See the [pinned versions](docs/bengine.md). All of these stay outside the standalone core and CLI.

The [camera comparison](docs/motion.md) uses CC0 normal and roughness maps from [Poly Haven](https://polyhaven.com/license). The [manifest](bench/polyhaven.txt) records their download URLs and SHA-256 values. Asset downloads are opt-in. Source textures are excluded from the repository. The analysis scripts optionally use NumPy, Pillow, FFmpeg and Noto Sans CJK fonts.

The optional [WebAssembly build](web/build.py) uses the same LodePNG revision, WASI SDK 35 and its [runtime components](web/NOTICES.md). The generated HTML includes the dependency notices. Browser tests use the optional Python Playwright package and a local Chromium installation.

The standalone benchmark uses the same initial set of Poly Haven CC0 assets and [six additional pairs](bench/holdout.txt). These images are downloaded only on request. The examples bundled with Studio are generated procedurally.

The [0.4 validation set](bench/validation.txt) adds twelve Poly Haven CC0 pairs. The optional interactive results view bundles only numerical measurements and material names. The generated sample maps and scaling fixture come from this project's procedural examples.

The [0.6 validation set](bench/unseen.txt) lists twelve further CC0 normal and roughness pairs from Poly Haven. The two unmodified 1K PNGs for [Rocks Ground 01](https://polyhaven.com/a/rocks_ground_01) are included in examples/ and Studio under [CC0](https://polyhaven.com/license). Their SHA-256 digests are checked during the web build. Other materials in that set have only URLs, checksums and measurements.

The [0.5 validation set](bench/blind.txt) adds twelve more CC0 pairs from [Poly Haven](https://polyhaven.com/license). The manifest pins each PNG by URL and SHA-256. It contains no texture data.

The [0.9 additional set](bench/angles.txt) references eight more CC0 pairs from Poly Haven by URL and SHA-256.

## Studio mesh

[Water Bottle](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/WaterBottle), Microsoft, 2017, [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/). The unmodified [geometry buffer](examples/WaterBottle.bin) from the glTF version has SHA-256 `e4921f2d0c0a03cf65286bd195f3688d4f99d7b6a58f25935e70d516d744156e`. No source textures are distributed. Studio reads the original UVs, positions, normals, tangents and triangle indices. The viewer uniformly scales the model.

The optional HDR benchmarks use [Studio Small 08](https://polyhaven.com/a/studio_small_08)
and [Venice Sunset](https://polyhaven.com/a/venice_sunset) from Poly Haven
([CC0](https://polyhaven.com/license)). The panorama files are downloaded only on request.

## 2.1–2.4 verification assets

[Poly Haven](https://polyhaven.com/license) publishes the 1K texture pairs in
[validation21](bench/validation21.txt), [polyhaven23](bench/polyhaven23.txt) and
[the additional wall control](bench/angles.txt) under CC0. The additional
HDR environments are Brown Photostudio 02, Kiara 1 Dawn, Kloppenheim 06 and
Spruit Sunrise. [ambientCG](https://ambientcg.com/license) publishes the
[second import collection](bench/ambient23.txt) under CC0. The validation
manifests hold URLs and checksums. The optional device kit also includes
the unmodified Stacked Stone Wall and Rocks Ground 01 PNG controls.
Third-party terms refer only to their respective components.

The 2.5 regression and 2.6 motion evaluation use [previously recorded controls](bench/validation21.txt)
and [24 additional pairs](bench/validation26.txt) from [Poly Haven, CC0](https://polyhaven.com/license).
The local device kit includes unchanged Stacked Stone Wall and Concrete Block Wall 02
normal and roughness PNGs in addition to Rocks Ground 01. See [angles](bench/angles.txt),
[validation21](bench/validation21.txt) and [unseen](bench/unseen.txt) for original URLs
and file hashes. The batch trials reuse the documented ambientCG and Poly Haven 2.3 manifests.
