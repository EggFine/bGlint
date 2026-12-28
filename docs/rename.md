# bGlint · 迁移到新名称 / Rename guide

项目从 GlintBake 更名为 **bGlint**。版本仍为 0.5.0。命令行和 C++ 标识符用小写 `bglint`，CMake 包使用 `bGlint`。请在新构建目录里重新配置和编译依赖项目。

The project is now **bGlint**. This naming change keeps version 0.5.0. Update scripts and source references together, then configure a fresh build directory and rebuild consumers.

| 位置 / Interface | 旧名称 / Before | 新名称 / Now |
| --- | --- | --- |
| Studio | `GlintBake.html` | `bGlint.html` |
| CLI | `glintbake` | `bglint` |
| Benchmark | `glintbake_bench` | `bglint_bench` |
| CMake | `find_package(GlintBake 0.5 CONFIG REQUIRED)` | `find_package(bGlint 0.5 CONFIG REQUIRED)` |
| Target | `GlintBake::core` | `bGlint::core` |
| Options | `GLINTBAKE_*` | `BGLINT_*` |
| Header | `<glintbake/bake.hpp>` | `<bglint/bake.hpp>` |
| C++ | `glintbake::` | `bglint::` |
| Shader directory | `GlintBake_SHADER_DIR` | `bGlint_SHADER_DIR` |
| GLSL / HLSL | `glintbake.glsl` / `glintbake.hlsli` | `bglint.glsl` / `bglint.hlsli` |

CLI 参数、着色器函数、纹理通道和采样方式保持不变。旧 KTX2 可继续使用。新文件的 `KTXwriter` 字段使用新名称，单层文件的元数据区缩短了 4 字节。历史评测中的字节数和旧版截图保留原始记录。

CLI flags, shader functions, texture channels and sampling rules are unchanged. Existing KTX2 assets remain usable. New files carry the new `KTXwriter` name, shortening single-layer metadata by four bytes. Historical measurements and earlier screenshots retain their original values.
