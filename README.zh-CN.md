# GlintBake

[English](README.md) · [双峰算法与实测](docs/dual.md) · [合成基准](docs/benchmark.md) · [路线图](docs/ROADMAP.md)

GlintBake 是独立的 C++23 材质烘焙工具。它把法线与粗糙度放在一起处理，先计算原始纹素在不同方向上的 GGX 反射，再为每一级 Mipmap 拟合材质参数。

**0.3.0** 新增离线烘焙台和可选的双峰拟合。规则刻槽的两组斜面会产生两道亮带。单峰模型把两道亮带合为一片，双峰模式允许一个纹素保存两组法线与粗糙度。默认输出仍为兼容旧版的单峰格式。

![离线烘焙台中，弧面刻纹的两道高光分别出现在参考积分和双峰拟合中。下方曲线显示选点的光照响应。](docs/studio.png)

## 直接试用

解压 Studio 包，在近期的桌面 Chrome 或 Edge 里打开 `GlintBake.html`。如果浏览器限制本地文件，在解压目录运行 `python3 open_studio.py`，Windows 可用 `py open_studio.py`。页面只在本机计算，首次使用也无需联网。源码中的 `web/index.html` 是模板，需先[构建成单文件](docs/dual.md#studio-build)。

1. 选“弧面刻纹”，拖动光源角度，在任一画面点选纹素。下方曲线可以看出单峰丢失的两个亮峰。
2. 切换到“绝对误差”，改变纹理层级。误差越亮表示偏差越大。曝光只改变画面显示。
3. 拖入一对 PNG 后点“烘焙两种方案”，按需导出单峰和双峰 KTX2。每个 PNG 最大 32 MiB、4,194,304 个像素。

[16 组真实材质的 48 条轨迹](docs/dual.md)中，双峰相对单峰的平均高光误差降低 10.94%，31 条改善，17 条退化。逐条降幅的中位数为 0.79%。去掉一组收益特别高的木桌，平均降幅为 4.81%。双峰需要两倍纹理数据和配套着色器，建议按材质选择。

## 编译命令行工具

需要 CMake 3.24 以上、支持 `std::ios::noreplace` 的 C++23 编译器和标准库。命令行测试还需要 Python 3.9 以上。首次构建命令行程序会下载固定版本的 [LodePNG](THIRD_PARTY.md)。单独使用核心库可离线构建。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
./build/glintbake examples/normal.png examples/roughness.png -o sample.ktx2
./build/glintbake examples/normal.png examples/roughness.png --method dual --json -o pair.ktx2
./build/glintbake_bench --check
```

Visual Studio 多配置构建的程序在 `build/Release/` 目录中，文件名为 `glintbake.exe` 和 `glintbake_bench.exe`。自带的 128 × 128 样例会生成 8 级纹理。工具会拒绝覆盖已有文件。

| 参数 | 用途 |
| --- | --- |
| `--method fit` | 默认，通过 41 个光照方向的反射拟合粗糙度 |
| `--method dual` | 在一个两层纹理数组内保存两组法线、粗糙度和权重 |
| `--min-improvement 0.10` | 双峰要求拟合误差相对降幅超过 10% |
| `--min-error-drop 0.005` | 双峰同时要求对数均方根误差至少下降 0.005 |
| `--json` | 输出尺寸、烘焙时间、字节数，双峰还会报告每级拆分数及拟合误差 |
| `--method box` | 按覆盖面积平均，作为基础对照 |
| `--method vmf` | 通过平均法线长度估算法线分布方差 |
| `--channel g` | 读取 glTF 金属度与粗糙度贴图的绿色通道，默认读取红色 |
| `--flip-y` | 翻转切线空间法线的 Y 分量 |
| `--threads N` | 将工作线程限制在 1 至 64 之间，默认自动选择 |

两张输入图需使用相同尺寸和 UV 映射，PNG 通道深度可分别为 8 或 16 位。16 位输入保留低字节参与计算。法线以 RGB 表示，Z 朝向正半球。粗糙度为感知粗糙度。命令行将像素作为线性数据处理，每张图最多 67,108,864 个像素。

输出为未压缩的线性 RGBA8 KTX2。使用默认单峰时，RGB 为映射到 [0, 1] 的法线，A 为粗糙度。双峰使用两层纹理数组，每层 RG 存法线 XY，B 存感知粗糙度，A 存权重。请保留已有的 Mipmap，关闭 sRGB 转换与透明度预乘。金属度和遮蔽通道需要单独保留。配套着色器提供 [GLSL](shaders/glintbake.glsl) 与 [HLSL](shaders/glintbake.hlsli) 两版。

## 集成核心库

在已有 CMake 项目中调用 `add_subdirectory(GlintBake)`，链接 `GlintBake::core`。也可通过 `cmake --install build --config Release --prefix 安装路径` 安装。下游配置时将 `CMAKE_PREFIX_PATH` 指向该目录，按[独立工程示例](tests/consumer/CMakeLists.txt)查找库和着色器。单独编译离线核心可设 `-DGLINTBAKE_CLI=OFF`。

[单峰 API](include/glintbake/bake.hpp) 直接返回包含第零级的浮点纹理链。[双峰 API](include/glintbake/dual.hpp) 的 `base` 为第零级，`mips[0]` 从第一级开始，用 `packDual` 量化为两层 RGBA8。

0.2 的 [bEngine 适配器](docs/bengine.md) 和[压缩后评测](docs/motion.md) 独立保留。0.3 的算法和测试可以完全脱离引擎运行。
