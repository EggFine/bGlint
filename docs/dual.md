# bGlint 0.3 · 哪些材质值得用双峰

**优先检查规则刻槽和同一块表面上光泽差异很大的材质。** 若两道高光在远处变成一片，可在 Studio 里转动灯光，查看双峰能否把亮带分开。默认单峰仍适合对纹理大小敏感的项目。双峰需要读取两层纹理，即使整张图没有一个纹素通过筛选，存储成本也相同。

[0.4 版的跨级校正、独立筛选及新评测](adaptive.md)

![弧面刻纹示例。下方虚线为逐纹素积分，橙色为单峰，黄绿色为双峰。](studio.png)

图中是有意构造的弧面刻纹。两组斜面在中心点的高光曲线有两个峰。Studio 在当前整数层级对所有纹素计算误差，选点曲线只反映选中的区域。曝光只影响显示。大覆盖区域的选点曲线使用分层抽样近似，图上的整体误差仍按完整面积积分。

## 烘焙和读取

```sh
./build/bglint examples/normal.png examples/roughness.png -o single.ktx2
./build/bglint examples/normal.png examples/roughness.png \
    --method dual --min-improvement 0.10 --min-error-drop 0.005 \
    --threads 4 --json -o pair.ktx2
```

输入为 UV 对齐、同尺寸、每通道 8 或 16 位的两张 PNG。法线为切线空间 RGB，Z 朝向正半球，`--flip-y` 可反转 Y。粗糙度为感知粗糙度，默认取红色，glTF 打包贴图通常用 `--channel g`。工具保留 16 位精度参与计算，输出统一量化为 8 位。输出文件须使用新名字。

| KTX2 | 单峰 `fit` | 双峰 `dual` |
| --- | --- | --- |
| 采样器 | 2D | 2D 数组，层 0 和层 1 |
| R、G | 法线 XY 映射到 [0, 1] | 同左，每层独立存储 |
| B | 法线 Z 映射到 [0, 1] | 感知粗糙度 |
| A | 感知粗糙度 | 本层权重，两层编码和为 255 |
| 每纹素 | 4 字节 | 8 字节 |
| 1024² 全链，含文件头 | 5,592,872 字节 | 11,185,296 字节 |

两种文件都是线性 `VK_FORMAT_R8G8B8A8_UNORM`。保留原有 Mipmap，禁用 sRGB 和透明度预乘。单峰解码为 `normalize(rgb * 2 - 1)`。双峰在两个固定数组层分别三线性采样，用 `xy = rg * 2 - 1`，再用 `sqrt(max(0, 1 - dot(xy, xy)))` 重建 Z 并归一化。**分别算两次 GGX，再用权重混合反射值**。先把两个法线混合会重新丢掉双峰。

[GLSL](../shaders/bglint.glsl) 和 [HLSL](../shaders/bglint.hlsli) 的 `glintSpecular` 接收单位切线空间方向，均指向观察者或光源。函数包含入射余弦，设菲涅耳为 1，外部可乘共同的菲涅耳项和光强。见[着色器测试](../tests/shaders)。两者已用 glslang 编译至 SPIR-V，尚未测量目标 GPU 上的成本。

C++ 的 [bakeDual](../include/bglint/dual.hpp) 返回归一化的第零级 `base` 和从第一级开始的 `mips`。`packDual` 返回两个 RGBA8 数组。第零级两层具有相同法线和粗糙度，权重字节分别为 128 和 127。合并的区域也用这样的重复表示，因而能与附近的双峰区域插值。XY 重建在接近地平线时对量化很敏感，即使合并也可能与单峰 RGB 结果不同。

## 每个纹素怎样决定是否拆分

1. 从第零级按精确覆盖面积取样，包括奇数尺寸下被部分覆盖的边界纹素。用归一化的平均法线和[单峰粗糙度搜索](benchmark.md)得到基线。
2. 在单位法线 XYZ 与感知粗糙度构成的四维空间中，以距离均值最远的样本和离它最远的样本为起点，进行最多五轮带面积权重的二类聚类。分界面可以反复计算，无需为每个源纹素分配类别缓存。对两组分别拟合 GGX。
3. 将单峰和双峰候选都按双层格式量化，再解码比较。权重先量化一层，再用 255 减去它得到另一层。参考值在整个区域平均法线的正视方向上取 41 个光照方向。每个方向先对线性反射取面积平均，再取 `log(1 + 反射)`。六组半角环等权，环内方向等权。
4. 只有对数均方根误差相对下降超过 10%，且绝对下降至少 0.005，才保留双峰。微小误差接近量化噪声时，相对变化会误导选择。`--min-improvement 1` 可强制全部合并以检查量化影响，仍然输出双层。
5. 交换两组的次序不影响单点着色，却会改变邻近纹素间的过滤结果。由粗到细参考父级，并在每层正向、反向、正向扫描邻域，尽量对齐同类峰。这是局部近似，未对纹理首尾接缝或 UV 岛做特殊处理。

`--json` 的 `mips` 从 LOD 1 开始。`split` 为实际拆分数，`single_probe_rmse` 和 `stored_probe_rmse` 是本级拟合方向上的基线与最终误差。两者只用于诊断，无法保证其他视角或跨级插值后的表现。

## 从文件读回的结果

在 Linux x86-64、GCC 14.2 Release、4 个工作线程下，对 16 对 Poly Haven 的 1024² 贴图各烘焙三种方案。48 个 KTX2 文件均通过 Khronos KTX 4.4.2 的严格验证。以下比较来自实际文件读回。每项先在一条轨迹内取均方根，再对轨迹等权求均值。降幅为 `1 − 双峰均值 / 单峰均值`，数值越大越好。

| 组别 | 轨迹 | Box 高光误差 | 单峰 | 双峰 | 高光降幅 | 高光改善 / 退化 | 帧间残差降幅 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 调整阈值的 10 组 | 30 | 0.03291673 | 0.02792400 | 0.02714871 | 2.78% | 18 / 12 | 1.14% |
| 固定参数后加入的 6 组 | 18 | 0.09467265 | 0.08230215 | 0.06950478 | 15.55% | 13 / 5 | 7.37% |
| 全部 16 组 | 48 | 0.05607520 | 0.04831580 | 0.04303224 | **10.94%** | **31 / 17** | **4.92%** |

- 单条轨迹的高光相对降幅中位数仅 **0.79%**。木桌 `wood_table_001` 的斜视轨迹改善 42.29%。依次拿掉一个材质重算，平均降幅在 4.81% 到 11.96% 之间，最低值对应拿掉木桌。
- 涂漆金属卷帘 `painted_metal_shutter` 三个方向都退化，正视近轴光的误差增幅为 **17.24%**。新加入的锈蚀金属 `rusty_metal` 在侧光下也增加了 11.92%。按材质和镜头决定是否采用双峰。
- 帧间残差均值从 0.05089099 降到 0.04838538，32 条改善。逐条降幅中位数为 0.53%，拿掉木桌后均值降幅为 1.87%。这个指标衡量相邻帧误差变化，对人眼感知的闪烁程度仍需另行验证。
- 16 次单独烘焙的耗时中位数为 Box 26.80 ms、单峰 1,088.32 ms、双峰 2,437.71 ms。计时排除 PNG 解码和 KTX2 写盘。共享机器负载有波动，每种方案每材质只测了一次。除第零级外，双峰实际拆分 29.04% 的纹素。
- 另一个候选 `painted_wooden_cabinet` 有两个 16 位法线纹素的蓝色值小于 32767，最低为 32731，触发正半球检查。保持校验规则并排除该输入。`rough_concrete_02` 的下载地址返回 404，未纳入测试。样本规模有限，暂不推断整个素材库的收益。

[逐条误差](standalone.csv) · [烘焙时间与文件大小](bakes.csv) · [汇总和逐材质剔除脚本](../bench/compare.py)

## 相机与误差定义

每种材质运行三条 96 帧轨迹。窗口为 112 × 96，沿 UV 平移，LOD 从 0.5 增至 3。按视角、带符号的光源角度和方位角，分别使用 near (0°, 7°, 0°)、off (0°, 26°, 37°) 和 oblique (55°, −36°, 123°)。覆盖区域保持正方形。

参考光照来自单层 KTX2 第零级解码后的 RGB 法线与粗糙度。逐纹素计算包含 1/π 的 GGX 直射镜面项，用二维前缀和对分数边界积分。所有方案对保存的材质参数做三线性插值后计算光照。参考和候选均使用单位菲涅耳、相关 Smith 遮蔽与 0.075 的感知粗糙度下限。`e = log1p(候选) − log1p(参考)`，高光误差取 e 的均方根，帧间项取相邻帧同一屏幕位置 e 之差的均方根。

实验不含透视缩短、环境反射、各向异性过滤、时域抗锯齿和 GPU 实测。0.2 使用引擎块压缩和另一套着色常数，指标不能跨版本直接比较。

## 复现评测

```sh
python3 bench/compare.py docs
python3 -m pip install numpy==2.3.5
python3 tests/standalone.py
python3 bench/standalone.py out/initial --bake build/bglint --materials out/materials --suite initial --download
python3 bench/standalone.py out/held --bake build/bglint --materials out/materials --suite holdout --download
python3 bench/compare.py out/held
```

第一条命令只用 Python 标准库。重新烘焙时选用新的结果目录。脚本只在指定 `--download` 时下载缺少的素材，并依据[第一组](../bench/polyhaven.txt)与[保留组](../bench/holdout.txt)清单验证 SHA-256。若 `ktx` 在 PATH 中则逐个验证。直接运行 `python3 bench/standalone.py out/held` 可用已生成的文件重算分数。仓库中的两份 CSV 由两次输出按行拼接，增加 `suite` 列标记来源。

## Studio build

安装 [WASI SDK 35](https://github.com/WebAssembly/wasi-sdk/releases/tag/wasi-sdk-35)，按[命令行步骤](../README.zh-CN.md)完成原生 Release 构建。将 `WASI_SDK_PATH` 指向含有 `bin/clang++` 的目录。

```sh
python3 web/build.py --sdk "$WASI_SDK_PATH" --png build/_deps/bglint_lodepng-src \
    --cli build/bglint --out out/bGlint.html
python3 web/open_studio.py out/bGlint.html
```

启动器仅在 127.0.0.1 的临时端口提供指定的 HTML，用 Ctrl+C 关闭。也可以直接用近期桌面 Chrome 或 Edge 打开构建后的 HTML。浏览器需支持本地 Worker 和 WebAssembly 异常处理。C++ 核心、PNG 解码器和 KTX2 写入器编译为单线程 WASM，嵌在页面内，每次烘焙创建独立 Worker。每张 PNG 限 32 MiB 和 4,194,304 像素，内存紧张或输入更大时使用 CLI。

```sh
python3 -m pip install playwright
python3 -m playwright install chromium
python3 tests/studio.py out/bGlint.html build/bglint
python3 tests/studio.py out/bGlint.html build/bglint --loopback
python3 tests/webgl.py out/bGlint.html
python3 tests/scene.py out/bGlint.html
```

第一项将 HTML 内容装入离线 Chromium 页。第二项先通过本机启动器加载页面，再断开浏览器网络。两项均检查三个合成示例、参数、选点、取消、错误恢复、六种候选、角度拟合和推荐结果的下载。样例的压缩及未压缩输出均与原生结果逐字节比较。最后两项分别检查着色器对比与 [3D 场景](scene.md)，包括内置石质地面的[角度拟合和计时](directional.md)。其他设备的浏览器策略、内存和浮点实现可能不同。
