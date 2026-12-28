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
