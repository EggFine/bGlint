# bGlint 2.8 SDK

[最小工程、安装、升级与回滚](v28/README.md)

## 集成

CMake 3.24 及 C++23。完整构建提供 bglint、bglint_ibl、bglint_bench、批处理脚本、头文件、核心库和 GLSL / HLSL 采样函数。新增 [WGSL 与可选 Vulkan 库](compute.md)、[Blender 材质脚本](blender.md)及[新版布局与结果](v2/README.md)。命令行工具需要支持 `std::ios::noreplace` 的标准库。Linux 和 Windows 的 CI 都会安装后编译[独立调用示例](../tests/consumer/main.cpp)，并运行已安装程序。

仅嵌入核心时，可从源码离线构建。

```sh
cmake -S . -B core -DCMAKE_BUILD_TYPE=Release -DBGLINT_CLI=OFF -DBGLINT_TESTS=OFF -DBGLINT_BENCH=OFF
cmake --build core --config Release
cmake --install core --config Release --prefix /path/to/bglint
```

将 `CMAKE_PREFIX_PATH` 指向安装目录。直接嵌入源码也可以使用 `add_subdirectory` 并链接相同目标。

```cmake
find_package(bGlint 2.0 CONFIG REQUIRED)
target_link_libraries(my_tool PRIVATE bGlint::core)
# bGlint_SHADER_DIR contains bglint.glsl and bglint.hlsli.
```

```cpp
#include <bglint/bake.hpp>
#include <bglint/version.hpp>
#include <utility>

auto makeMips(bglint::Level image) {
    static_assert(bglint::versionMajor == 2);
    return bglint::bakeOwned(std::move(image), {bglint::Method::fit, 1});
}
```

传入 `Level` 时宽高须为正整数，pixels 从左上开始按行排列。每个 Texel 的法线 xyz 在切线空间中，分量范围按有符号浮点解释，向量非零、Z 非负。粗糙度为 [0,1] 的感知值。库会规范化法线。无效输入抛出 `std::invalid_argument`，分配失败和系统线程错误可向调用方传播。保留原始数据时使用接受 span 的 `bake`。外部已经使用作业系统时可将单次烘焙线程数设为 1。

## 2.x 兼容范围

- 稳定接口为 `bGlint::core`、`bglint/version.hpp`、`bglint/bake.hpp`、`dual.hpp` 和 `adaptive.hpp` 的已公布入口，原有 CLI 基本参数和已标明的纹理通道语义。2.x 的兼容目标是保持已有调用可重新编译。可新增字段、候选和诊断。旧的 KTX2 布局继续由原采样函数解释。SDK 升级后应重新编译应用。
- 二进制接口受编译器、标准库、运行库及构建类型影响。Windows 包为 x64 Release，使用 MSVC 动态运行库，需配套的 Microsoft Visual C++ x64 Redistributable。Debug、不同架构或工具链请从源码构建。2.x 不保证跨构建逐字节一致，也不固定未来自动推荐的计算结果。需要复现时一并保留构建版本、输入、选项、JSON 和 KTX2。
- 角度拟合、压缩优化、图集和环境光积分为可选扩展。其诊断与算法细节仍可能调整。尤其是 radial 和压缩反馈仍属实验功能。源码中 src/ 的内部符号、网页 DOM 和基准脚本不在 SDK 兼容承诺内。
- 1.x 或 0.x 应用升级时更新 find_package 版本，从旧版生成的纹理无需统一重烘焙。默认 fit 和 auto 候选策略沿用已有行为。所有纹理均以线性数据导入，保留已有 Mipmap，关闭 sRGB、预乘和导入时的通道重排。

## 读取烘焙结果

| CLI JSON schema | 数据 | 采样 |
|---|---|---|
| 1 | 普通 RGBA8 或双层数组，检查 layers | 单层 glintSingle，双层 glintSpecular |
| 2 | 格式看 format，角度布局还要读取 angular_method | 普通 BC7 用 glintSingle，普通双图用 glintPair，角度双图用 glintDirectionalPair 或 glintRadialPair |
| 3 | 单图 directional 或 radial，检查 layout | glintDirectional 或 glintRadial |
| 4 | clamp 或 UV 图集，检查 max_lod 和 stop | glintSingle，限制最大纹理层和最大采样 LOD |
| 5 | guarded，按 layout 分派 | single-xyz-r-v1 用 glintSingle，radial-xyz-peak-v1 用 glintRadial |
| 6 | ellipse-xyz-r-q-v1 两层数组 | glintEllipse，第二层 RG 为双角向量 |

批处理清单和报告另有独立的 schema。单次 CLI 报告位于 jobs 列表各项的 bake 字段。解析器宜按入口和 schema 分派，忽略未知字段，遇到未知布局时停止载入。角度布局的单图 BC7 继续使用与 schema 3 对应的采样函数。着色器中的 v 和 l 是指向观察者和光源的单位向量，直接高光输出包含 N·L，采用 F=1。

## 验证范围

核心、着色器编译、CLI、缓存修复、独立解码器、安装和浏览器用例见[自动检查](../.github/workflows/ci.yml)。浏览器在 SwiftShader 上验证离线处理、KTX2 上传、交互、读回和计时统计。尚无物理集显、独显对照数据，也未覆盖任意引擎的导入设置和真实生产项目。GPU 成本及接入后的画质仍需用目标内容验证。

### 0.9 文件兼容性复测

在同一 Linux x86-64 构建环境中，用 0.9.0 和 1.0.0 分别烘焙仓库自带的 128² 波纹输入。
[11 种配置、12 个文件](v1/compatibility.csv)的像素格式、尺寸、层数、数据格式描述符和每级有效载荷逐字节一致。
两个版本的文件都经过 KTX 官方工具校验。写入器版本及其他容器元数据不参与逐字节比较。
这组固定输入用来检查迁移时可能发生的布局变化，无法覆盖所有材质与编译器。

```sh
python3 bench/compatibility.py /path/to/0.9/bglint build/bglint check.csv
```
