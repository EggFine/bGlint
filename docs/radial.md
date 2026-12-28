# 径向拟合

```sh
build/bglint examples/normal.png examples/roughness.png --method radial -o radial.ktx2 --json
```

这个显式选项使用一张线性 RGBA8。着色器调用 `glintRadial` 或 `glintRadialLod`。不要开启 sRGB、预乘、法线重编码或重建 Mipmap。原来的 `directional` 仍用 `glintDirectional`。自动推荐保留旧策略。

## 为什么保留 Z

[0.9 斜视评测](directional.md)的 25 条高光退化中，20 条发生在反向光照下。用相同纹理和镜头逐项替换。A 用单层推荐的 XYZ 与峰值粗糙度，B 改为过滤 XY 后重建 Z，C 再将 XY 换成均值法线，D 最后启用 0.9 的双粗糙度插值。以 −148°、4× 为例，石墙 stacked_stone_wall 在 B 就退化约 7.76%。裂纹混凝土在 B 上改善 0.13%，C 上退化 6.48%。两者的原因不同。

## 通道和权重

- 第零级和原单层推荐逐字节一致。缩小层先取推荐方向和峰值粗糙度。以均值法线为参考坐标，用原八方位积分求出偏峰粗糙度。峰值与偏峰的正差截在 0 至 0.4 之间，作为法线向量的缩短量，量化后写入 RGB。A 仍存峰值粗糙度。KTXwriter 包含 `radial-xyz-peak-v1`。
- 过滤后从 RGB 还原向量，单位方向用于着色。其长度亏损同时受方向混合影响，不能当作无损数据。将亏损截在 0 至 0.22 并乘 0.85。用 N·H 在 30° 至 45° 之间的平滑过渡，和 V·L 在 60° 至 30° 之间的平滑过渡相乘，限定修正区域。角度来自切线空间中指向光源和相机的单位向量。每盏直射光仅计算一次 GGX。这些界限为经验参数。
- C++ 使用 `bakeRadial`，或复用单层自动结果调用 `makeRadial`。JSON 的 `audit` 使用 2 个视照组合、4 个方位和 2 种滤波宽高比，逐组比较 128 个位置的对数误差。幅度同时超过 1% 和绝对值 0.00001 时计入风险。它是预警，不能替代场景测量。
- 在 Studio 选择石质地面，烘焙完成后进入 3D 场景。点“斜视对比”加载平面，再点“径向扫光”固定当前视角并转动灯光。查看逐帧绝对对数误差之差，青色代表右侧更接近参考，橙色代表左侧更接近参考。误差计算不含环境光与时序滤波。

## 复测

使用[本机构建](../README.zh-CN.md)和[离线工作台](dual.md#studio-build)。需要 Python Playwright 与 Chromium。下列命令写入新目录。首次下载使用带哈希的 Poly Haven CC0 清单。留出组在算法冻结后单独运行。

```sh
python3 bench/radial.py out/runs --cli build/bglint --materials out/materials --download
python3 bench/radial.py out/runs --held --cli build/bglint --materials out/materials --download
python3 bench/radial.py out/runs --html out/bGlint.html --out out/radial.csv
python3 bench/radial.py out/runs --html out/bGlint.html --out out/controls.csv --case controls
python3 bench/radial.py out/runs --html out/bGlint.html --out out/directional.csv --case directional
python3 bench/radial.py out/runs --html out/bGlint.html --out out/held.csv --held
python3 bench/radial_report.py out
```

历史一致性检查需要相同的过滤实现，其他驱动的读回值可能不同。加密复测包含 22 条同向光轨迹和 11 条原高光或帧间退化超过 5% 的轨迹。加密复测独立报告。

## 实测结果

Linux Chromium 156，ANGLE Vulkan SwiftShader，直接光照。统计使用两侧轨迹误差的均值之比。以下正数表示相对原单层自动方案的误差降幅。所有组均使用独立整幅测量，时间不代表物理 GPU。

| 组别 | 条数 | 平均高光降幅 | 平均帧间降幅 | 高光退化超过 1% |
| --- | ---: | ---: | ---: | ---: |
| 原角度拟合，标准 | 66 | 8.90% | 1.84% | 17 |
| 径向拟合，标准 | 66 | 10.69% | 3.43% | 0 |
| 其中同向光斜视 | 22 | 34.48% | 12.46% | 0 |
| 其中反向光斜视 | 22 | 0.54% | 0.36% | 0 |
| 补充光照 | 44 | 2.88% | 1.54% | 1 |
| 256 点复测高风险组 | 11 | 0.87% | 0.58% | 1 |
| 留出的 8 组新材质 | 80 | 2.79% | 0.64% | 2 |

[标准组](v10/radial.csv)仍有 7 条轻微退化，最大 0.41%。补充光照下最差为 synthetic_wood 在 105° 时的 6.24%，256 点复测为 6.46%。[原方案](v10/directional.csv)的历史轨迹和 0.9 对齐至小数点后九位。[B 与 C](v10/controls.csv)均只使用峰值粗糙度。

[留出组](v10/held.csv)按固定种子 1042 从此前未用的贴图中选取，烘焙前锁定[哈希及下载地址](../bench/validation10.txt)。最差记录 exterior_wall_cladding_03 在 32°、4× 下高光误差从 0.002358 增至 0.002702，上升 14.58%。这是独立组未达到 5% 上限的实测失败。预检的 16 组有 6 组报出风险。保留显式选择，不将径向拟合放进默认推荐。运行 `python3 bench/radial_report.py docs/v10` 核对原始统计。

## 逐帧检查与设备计时

在上述 runs 目录准备完毕后，以下命令导出原有 11 条高风险轨迹的逐帧数据。
附加 `--case directional` 可复测旧布局，附加 `--held` 则仅复测留出组最差样例。三次使用不同输出文件和目录。

```sh
python3 bench/radial.py out/runs --html out/bGlint.html --out out/check.csv --diagnostics out/check
python3 bench/frame_report.py docs/v10
python3 bench/measure_timing.py out/bGlint.html device.json --method radial --runs 3 --driver "$DRIVER_VERSION"
python3 bench/timing_report.py device-1.json --require-device-timer
```

[原角度方案](v10/directional)、[径向方案](v10/radial)和[留出组反例](v10/held)都保存了 12 帧的两侧误差与重叠像素数。第一帧没有上一帧，帧间值为空。PNG 对应右侧减左侧高光 RMSE 差最大的帧，按绝对对数误差差值着色。青色表示右侧更接近参考，橙色表示左侧更接近参考。亮度以本条轨迹的左侧 RMSE 归一化，不宜跨图比较颜色强度。

计时需在集显和独显上分别运行，先将 DRIVER_VERSION 设为本机驱动版本。每轮独立启动浏览器，预热 4 对、记录 24 对，核对每份报告的中位数和 P95。设备字段来自 WebGL，驱动版本由操作者记录。用 `--software-test` 可检查 SwiftShader 下的计时代码，软件结果会被设备验证拒绝。尚无已验证的物理 GPU 计时。
