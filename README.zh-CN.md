# bGlint

[English](README.md) · [联合校正与评测](docs/joint.md) · [双峰格式](docs/dual.md) · [合成基准](docs/benchmark.md) · [路线图](docs/ROADMAP.md) · [改名迁移指南](docs/rename.md)

bGlint 是独立的 C++23 材质烘焙工具。它把法线与粗糙度放在一起处理，先计算原始纹素在不同方向上的 GGX 反射，再为每一级 Mipmap 拟合材质参数。

**2.16.0** 可以[预览和恢复批量复核](docs/v213/README.md)。用 `--plan` 查看要测的轨迹，用 `--resume 目录` 保存已完成的重复读数，中断后重跑原命令。两套各 50 种材质共 500 次检查，222 次实测、278 次复用，结果与历史记录一致。Studio 增加[固定镜头扫光](docs/v214/README.md)，可以直接跳到误差最大的帧对。

**单层试验止于开发验证。** [新烘焙方法](docs/v215/README.md)在 288 条轨迹中有 4 条超限。即使逐材质事后选择最好的合规文件，高光误差相对常规单层的降幅也只有 0.0659%，目标为 2.8475%。保留原策略、布局和严格交付规则。请按项目轨迹复核，必要时用 `--single 材质名` 整张回退。[升级、回退和本地验收](docs/v216/README.md) · [上一版的独立验证](docs/v211/README.md)。主许可证未定，物理显卡与外部复用尚待验证。

本版本提供[可离线构建的 C++23 SDK](docs/sdk.md)、[批处理与缓存](docs/batch.md)、[UV 岛留边](docs/atlas.md)、[压缩布局](docs/compression.md)和[实拍 HDR 环境光验证](docs/ibl.md)。Windows x64、Linux x86-64 和离线 Studio 的构建产物可在 [GitHub Actions](https://github.com/EggFine/bGlint/actions/workflows/ci.yml) 中下载。Studio 用于单材质预览和导出。图集、批处理和真实环境光积分通过原生工具运行。

默认使用 `fit`。**guarded** 对每种材质复核一次，在常规单层和径向拟合间选择。[8 种新增材质、80 条轨迹](docs/v2/README.md)中，相对 1.0 单层 auto，高光误差平均降低 2.76%，帧间误差降低 1.57%，最差高光误差增加 0.113%。旧留出组全部使用径向拟合时，最差增加 14.58%。采用 guarded 后，同组最差增加 0.042%。上述结果来自软件 WebGL。

试用 `build/bglint examples/normal.png examples/roughness.png --method guarded --json -o surface.ktx2`。请按 JSON 中的 layout 绑定着色器。只支持常规解码时使用 `--method auto --max-layers 1`。

[2.0 实测与升级](docs/v2/README.md) · [Vulkan 与 WebGPU](docs/compute.md) · [Blender 材质](docs/blender.md)。在 Studio 点“材质实测”可筛选轨迹。“材质诊断与格式建议”可检查 96 组采样，并在自己的贴图上比较两种压缩格式。

![石质地面在连续扫光下的分屏、逐帧误差和热图](docs/v10/heat.png)

```sh
build/bglint examples/normal.png examples/roughness.png --method auto --max-layers 1 --json -o single.ktx2
python3 tools/bglint_batch.py examples/batch.json --cli build/bglint --out baked --cache .cache/bglint --jobs 2 --threads 2
```

## 直接试用

解压 Studio 包，在近期桌面 Chrome 或 Edge 里打开 `bGlint.html`。如果浏览器限制本地文件，在解压目录运行 `python3 open_studio.py`，Windows 可用 `py open_studio.py`。所有运算都在本机完成，首次使用也无需联网。源码中的 `web/index.html` 是模板，需先[构建成单文件](docs/dual.md#studio-build)。

试用新功能时，先选 **石质地面**，等本机烘焙完成后点 **3D 场景 → 斜视对比**。点 **径向扫光**，在同一视角把光源从 32° 转到 −148°。移动帧号滑块查看每帧误差图，青色区域表示右侧更接近参考，橙色区域表示左侧更接近参考。点“测量绘制耗时”能分别检查两侧材质，支持导出逐对计时与统计值。缺少设备计时扩展时会明确标为含 CPU 提交和读回的同步耗时。也可以在支持设备计时的机器上[复测固定镜头](docs/directional.md#固定镜头复测)。

1. 选“交错波纹”，将纹理层级调到 1.5，拖动光源与观察角度，点选纹素检查高光曲线。
2. 切换到“混合光泽”，在“仅单层”和“允许双层”之间切换。观察推荐、移动误差和文件大小的变化。
3. 拖入一对 PNG，点“烘焙并评估”。可导出推荐结果、六种候选、独立的角度、径向拟合结果和 JSON 评估。每个 PNG 最大 32 MiB、4,194,304 像素。
4. 点“着色器对比”，拖动分界线查看实际打包的纹理。点“校验右侧”比较 1,024 个 WebGL 2 着色器读回值与 CPU 结果。未启用 WebGL 时仍可使用主界面和导出功能。
5. 点“3D 场景”，把左侧设为 vMF，拖动调整视角，点“测量移动误差”。可导出 12 帧的逐帧结果。要检查压缩纹理，先在导出区运行“GPU 块压缩”，再进入场景。左侧对照始终使用未压缩数据。
6. 页尾“0.5 实测存档”保留旧数据，可选择验证集、镜头或版本基准。0.6 至 0.9 的数据和复算命令见[自动筛选](docs/guard.md)、[压缩](docs/compression.md)、[三维测量](docs/scene.md)和[斜视评测](docs/directional.md)。

0.5 版在 [40 组材质的 160 条轨迹](docs/joint.md)中，自动模式相对原单峰平均高光误差降低 9.33%，帧间误差降低 5.80%。高光改善 145 条、持平 12 条、退化 3 条。文件总量增加 7.50%。限定单层时，文件大小与基线一致，平均高光误差降低 7.31%。在原有 28 组材质上，自动模式的高光误差降幅从 5.38% 提高到 7.84%。评测使用 CPU 直射高光模型，尚未测量硬件 GPU 性能。

## 编译命令行工具

需要 CMake 3.24 以上、支持 `std::ios::noreplace` 的 C++23 编译器和标准库。命令行测试还需要 Python 3.9 以上。首次构建命令行程序会下载固定版本的 [LodePNG](THIRD_PARTY.md)。单独使用核心库可离线构建。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
./build/bglint examples/normal.png examples/roughness.png -o sample.ktx2
./build/bglint examples/normal.png examples/roughness.png --method auto --max-layers 1 --json -o one.ktx2
./build/bglint examples/normal.png examples/roughness.png --method auto --json -o selected.ktx2
./build/bglint examples/rocks_ground_01_nor_gl.png examples/rocks_ground_01_Rough.png --method directional -o rock.ktx2 --json
./build/bglint_bench --check
```

Visual Studio 多配置构建的程序在 `build/Release/` 目录中，包括 `bglint.exe`、`bglint_ibl.exe` 和 `bglint_bench.exe`。自带的 128 × 128 样例会生成 8 级纹理。工具会拒绝覆盖已有文件。

| 参数 | 用途 |
| --- | --- |
| `--method fit` | 默认，通过 41 个光照方向的反射拟合粗糙度 |
| `--method refine` | 只校正第一级及以下分辨率的粗糙度，使用单层布局 |
| `--method joint` | 同时调整缩小层的法线和粗糙度。法线相对原单峰最多偏转 3° |
| `--method radial` | 实验性单层布局，法线向量长度编码偏峰修正，须用 glintRadial |
| `--address clamp` | 边界夹取，仅支持未压缩的 fit、vmf、box |
| `--islands charts.png --padding 1` | UV 岛 ID 图和每级留边像素数，读取报告中的 max_lod |
| `--method directional` | 独立单层布局，RG 为法线 XY，B 为远离峰值的粗糙度，A 为峰值附近的粗糙度。须用 glintDirectional |
| `--method auto` | 自动比较六种方案，整张材质只选一次 |
| `--format bc7` | 单张线性 BC7，通道语义沿用对应的未压缩布局 |
| `--format bc5-bc7` | BC5 存法线 XY，用 `--roughness-output file.ktx2` 另存 BC7，常规取 G 粗糙度，角度和径向取 RG 还原 ZW |
| `--feedback` | 仅压缩自动模式，尝试第二次编码，实验功能 |
| `--legacy` | 在未压缩的自动模式中使用 0.5 选择策略 |
| `--no-joint` | 恢复 0.4 自动策略，隐含 `--legacy` |
| `--max-layers 1` | 自动筛选只比较单层方案，跳过双峰计算 |
| `--method guarded --json` | 根据 layout 使用 glintRadial 或 glintSingle |
| `--method ellipse` | 两层 RGBA8 各向异性 GGX，使用 glintEllipse |
| `--method auto --format bc7 --perceptual` | 在过滤与解码后复核块级改动，也支持 bc5-bc7 |
| `--islands charts.png --atlas-taps 8` | 为 glintAtlasLod 保留每侧 4 纹素 |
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

默认输出为未压缩的线性 RGBA8 KTX2。使用默认单峰时，RGB 为映射到 [0, 1] 的法线，A 为粗糙度。双峰使用两层纹理数组，每层 RG 存法线 XY，B 存感知粗糙度，A 存权重。请保留已有的 Mipmap，关闭 sRGB 转换与透明度预乘。金属度和遮蔽通道需要单独保留。配套着色器提供 [GLSL](shaders/bglint.glsl) 与 [HLSL](shaders/bglint.hlsli) 两版。

## 集成核心库

在已有 CMake 项目中调用 `add_subdirectory(bGlint)`，链接 `bGlint::core`。也可通过 `cmake --install build --config Release --prefix 安装路径` 安装。下游用 `find_package(bGlint 2.0 CONFIG REQUIRED)`，配置时将 `CMAKE_PREFIX_PATH` 指向该目录，按[独立工程示例](tests/consumer/CMakeLists.txt)查找库和着色器。单独编译离线核心可设 `-DBGLINT_CLI=OFF`。

[单峰 API](include/bglint/bake.hpp) 直接返回包含第零级的浮点纹理链。[双峰 API](include/bglint/dual.hpp) 的 `base` 为第零级，`mips[0]` 从第一级开始，用 `packDual` 量化为两层 RGBA8。

[自动筛选 API](include/bglint/adaptive.hpp) 返回共享第零级 `dual.base`，从第一级开始的纹理链 `boxMips`、`vmfMips`、`fitMips`、`refinedMips`、`jointMips` 和 `dual.mips`，以及评估结果 `assessment`。将 `AdaptiveOptions::allowDual` 设为 false 可省去双峰计算。用 `allowJoint` 控制联合校正，`chain.singleMips(chain.assessment.single)` 获取最优单层候选的缩小层。默认按可重复平铺的贴图处理，UV 图集或边缘钳制材质建议先单独验证。

[角度拟合 API](include/bglint/directional.hpp) 提供 `bakeDirectional` 和 `makeDirectional`，后者可复用已完成的带 vMF 对照的烘焙。详细通道和调用方式见[使用说明](docs/directional.md)。

0.2 的 [bEngine 适配器](docs/bengine.md) 和[压缩后评测](docs/motion.md) 独立保留。当前算法、工作台与测试均可独立运行。

## 历史版本

**0.9.0** 新增[角度拟合与独立绘制计时](docs/directional.md)。一张 RGBA8 同时保存法线 XY 和两个粗糙度，配套着色器根据光照角度计算直射高光。原先六条退化轨迹和八组新材质的 16 条同类轨迹全部改善。对照原单层自动模式，全部 66 条标准轨迹中有 41 条改善、25 条退化，默认策略保持不变。

![石质地面自动单层与角度拟合的同镜头测量](docs/v09/rocks.png)

**0.8.0** 在离线工作台中加入 [3D 场景与移动镜头测量](docs/scene.md)。把同一对贴图放到水瓶、金属环或斜视平面上，直接检查实际导出的 Mipmap。可以切换环境反射、各向异性过滤和时序抗锯齿。自动选择也会在某些镜头上退化，建议在目标视角下复测。

**0.7.0** 支持单张 BC7 及 BC5 法线与 BC7 粗糙度的双贴图布局。工作台可在导出区选择 GPU 块压缩。详见[压缩后选择、通道约定与评测](docs/compression.md)。

**0.6.0** 在自动模式中引入 vMF 对照、面积平均和 24 个方向的退化检查。[筛选规则与 52 组实测](docs/guard.md)。为复现 0.5，请指定 `--method auto --legacy`。

**0.5.0** 新增单层法线与粗糙度联合校正。已有单层流程可使用 `--method auto --max-layers 1`。渲染器支持双层数组时可使用 `--method auto`，根据输出层数选择着色器。默认方法仍是 `fit`，需要保留 0.4 候选集时用 `--method auto --no-joint`。
