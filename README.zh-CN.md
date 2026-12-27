# GlintBake

[English](README.md) · [立项与验收](docs/ROADMAP.md) · [bEngine 接入](docs/bengine.md) · [基准方法](docs/benchmark.md)

GlintBake 是一个 C++23 离线材质预处理库。它同时读取法线和粗糙度贴图，估计原始表面在不同光照下的反射，再给每一级 Mipmap 拟合粗糙度。渲染器仍可使用每个纹素一个法线和一个粗糙度的材质模型。

**0.2.0**　新增 16 位 PNG 输入、跨层级 CPU 并行、可选 bEngine 导入适配器与压缩后自动筛选。核心库可以独立使用。

[动态测试](docs/motion.md) 覆盖 10 组真实材质与 30 条轨迹。相对 bEngine 原生缩小，固定拟合的平均高光误差降低 14.67%，7 条轨迹出现退化。自动模式将退化降到 1 条，平均高光误差降低 6.92%。测量针对 CPU 直射高光模型。

![两种材质的高光对比。细砂面的拟合接近参考结果，双斜面刻槽的两个峰仍被合并。](docs/highlights.svg)

左边是细砂面，右边是双斜面刻槽。两组法线的平均方向和平均向量长度相同。第一行分别计算 64 个纹素的反射再取平均。下面三行各用一个纹素表示整块表面。单峰拟合可以逼近细砂面的宽高光，无法完整保留刻槽的两个亮峰。

[查看压缩后的实际材质对比和失败样例](docs/motion.md)

## 先跑一张贴图

需要 CMake 3.24 以上、支持 `std::ios::noreplace` 的 C++23 编译器和标准库。命令行测试还需要 Python 3.9 以上。首次构建命令行程序会下载固定版本的 [LodePNG](THIRD_PARTY.md)。单独使用核心库可离线构建。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
./build/glintbake examples/normal.png examples/roughness.png -o sample.ktx2
./build/glintbake_bench
```

Visual Studio 多配置构建的程序在 `build/Release/` 目录中，文件名为 `glintbake.exe` 和 `glintbake_bench.exe`。自带的 128 × 128 样例会生成 8 级纹理。工具会拒绝覆盖已有文件。

| 参数 | 用途 |
| --- | --- |
| `--method fit` | 默认，通过 41 个光照方向的反射拟合粗糙度 |
| `--method box` | 按覆盖面积平均，作为基础对照 |
| `--method vmf` | 通过平均法线长度估算法线分布方差 |
| `--channel g` | 读取 glTF 金属度与粗糙度贴图的绿色通道，默认读取红色 |
| `--flip-y` | 翻转切线空间法线的 Y 分量 |
| `--threads N` | 将工作线程限制在 1 至 64 之间，默认自动选择 |

两张输入图需使用相同尺寸和 UV 映射，PNG 通道深度可分别为 8 或 16 位。16 位输入保留低字节参与计算。法线以 RGB 表示，Z 朝向正半球。粗糙度为感知粗糙度。命令行将像素作为线性数据处理，每张图最多 67,108,864 个像素。

输出是未压缩的线性 RGBA8 KTX2。RGB 为映射到 [0, 1] 的法线，A 为粗糙度。导入时应保留现成的 Mipmap，关闭 sRGB 转换与透明度预乘。输入中的金属度和遮蔽通道需要单独保留。

## 用于引擎

在已有 CMake 项目中调用 `add_subdirectory(GlintBake)`，将 `GlintBake::core` 链接到资产构建工具。[核心 API](include/glintbake/bake.hpp) 直接返回浮点纹理链。bEngine 可以取法线 XY 给 BC5，取粗糙度给 BC7 的绿色通道，保留原有材质布局。

[适配器](integrations/bengine/include/glintbake/bengine.hpp) 可在压缩时选择固定拟合、vMF 或自动筛选。自动筛选会在压缩后比较候选与原生结果，缓存最终一对纹理。引擎缓存禁用或遇到共享冲突时保留原流程。详见 [glTF 接入与联测](docs/bengine.md)。

[合成测试](docs/benchmark.md) 比较未压缩的方向响应。[真实材质测试](docs/motion.md) 包含 BC5 / BC7 读回、连续移动、首次与再次导入成本。GPU 帧时间、实际显存与游戏场景表现仍待实测。
