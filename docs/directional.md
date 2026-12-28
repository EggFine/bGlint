# 0.9 · 斜视角下的高光

在 Studio 中选择 **石质地面**，等本机完成烘焙，再打开 **3D 场景 → 斜视对比**。左边使用原单层自动选择的结果，右边使用角度拟合。测量在完整画面上进行。将灯光从 32° 改为 −148°，点 **测量移动误差**，可以看到同一张材质的收益随灯光方向变化。设备支持时使用 4× 各向异性，否则该预设使用普通三线性过滤。

![同一块石质地面上比较原单层推荐和角度拟合](v09/rocks.png)

[这组镜头的逐帧结果](v09/rocks.json)中，32° 灯光下高光误差从 0.026011 降至 0.017660。将光源转到 −148° 复测时，误差从 0.053125 增至 0.054612。

## 误差从哪里来

0.8 的[三维评测](scene.md)有六条未压缩轨迹相对 vMF 退化，全部发生在相机斜视平面、光源与相机偏向同一侧时。将每个像素的参考采样量从 64 提至 256 后，这六条的高光误差仍高于 vMF。仅提高参考密度无法解释这组失败。

[原始拟合](../src/internal.hpp)固定观察方向与均值法线对齐，拟合半程向量与法线夹角 0° 至 30° 的反射。后续校正仍侧重峰值附近。远离峰值时，单个粗糙度很难同时匹配反射峰的宽度和远处的亮度。0.9 给这两个区域各存一个粗糙度。它是针对直接光照的近似，仍需在实际镜头下验证。

## 纹理和调用方式

```sh
build/bglint examples/rocks_ground_01_nor_gl.png examples/rocks_ground_01_Rough.png \
  --method directional -o rock-directional.ktx2 --json
```

`--method directional` 是独立选项。原有 `fit` 默认值和 `auto` 选择策略保持不变。新文件为一层线性 RGBA8 KTX2，禁止 sRGB、预乘或重新生成 Mipmap，按重复寻址和三线性过滤采样。当前不支持 BC7、BC5 + BC7、双峰或旧版选择选项。完整 1K 链的像素数据与普通单层同为 5,592,404 字节，新文件 5,592,900 字节，比普通单层多 32 字节的标记与对齐开销。

| 通道 | 含义 |
| --- | --- |
| RG | 归一化平均法线 XY，映射至 [0, 1]。在过滤后重建非负 Z |
| B | 偏离高光峰时的感知粗糙度 |
| A | 高光峰附近的感知粗糙度，来自现有单层选择 |

第零级 B 与 A 相同。与保留 XYZ 的旧布局相比，XY 过滤后重建 Z 在强起伏法线上可能产生额外误差。JSON 的 `layout` 和 KTXwriter 字段均带有 `directional-xy-tail-peak-v1`，`peak_source` 标明 A 通道的来源。即使来源是 joint，RG 也使用均值法线。不要把 B 当成 Z。

- C++ 可调用 [bakeDirectional](../include/bglint/directional.hpp)。已有带 vMF 的自动烘焙结果时，调用 `makeDirectional(chain)` 复用单层选择，节省一次烘焙。
- [GLSL](../shaders/bglint.glsl) 使用 `glintDirectional(material, uv, v, l)`，[HLSL](../shaders/bglint.hlsli) 使用 `glintDirectional(material, samplerState, uv, v, l)`。需要显式层级时使用对应的 `glintDirectionalLod`。多光源场景可在循环外采一次贴图，每个光源调用 `glintEvaluateDirectional(data, v, l)`。
- v 与 l 是切线空间中指向观察者和光源的单位向量。返回值包含 N·L，菲涅耳设为 1。环境反射预览使用 A，避免改变直射灯位置时环境反射也跟着改变。此方法没有求解完整的环境光积分，也没有证明能量守恒。

## 拟合过程

1. 用既有 24 方向单层规则确定峰值附近使用的粗糙度。每个缩小层直接从第零级按精确面积积分，奇数尺寸和一维纹理使用相同的覆盖规则。
2. 在均值法线周围均匀取八个方位。每个方位的视线和光线在法线同一侧，分别倾斜 70° 和 50°，半程角为 60°。先按面积平均原始纹素的响应，再对每个方位取 log(1 + 响应)，最后对八个方位求平均。这样可直接最小化旋转对称模型在八个方向上的对数平方误差。
3. 对均值法线，60° 半程角处的 GGX 响应随粗糙度单调增加。[实现](../src/directional.cpp)用有序表二分查找，比较两侧量化码的误差，写入 B。独立测试用另一种 Smith 表达式遍历所有有效码验证选择。
4. 运行时令 h = normalize(v + l)，权重为 `smoothstep(cos(45°), cos(30°), dot(n,h))`。在 B 和 A 之间平滑插值，然后只计算一次 GGX。这里使用过滤后的法线 n。沿纹理切线方向旋转灯光时，过渡区会跟随表面局部细节。

## 实测与局限

[主表](v09/angles.csv)包含 11 组 1K 材质的 66 条标准轨迹和 22 条高密度复测。[补充表](v09/sweep.csv)另有 44 条中间光照角度。每条沿用相同的 [12 帧屏幕空间测量](scene.md)。左侧 vMF 与原自动结果的 18 条历史记录复算到小数点后九位完全一致。

旧三组用于设计方案。另八组按固定随机顺序选取，排除尺寸不符的 polar_fleece 和含负 Z 法线的 medieval_wood，输入的 [SHA-256 与地址](../bench/angles.txt)已固定。新增组的结果没有用于调参。浏览器为 Linux Chromium 156，ANGLE Vulkan SwiftShader。所有结果只覆盖直接高光，排除时序抗锯齿和环境反射。下表所有降幅相对 **0.8 单层自动模式**，按 1 减两侧误差均值之比计算。负数表示变差。

| 条件 | 轨迹 | 高光误差降幅 | 帧间误差降幅 | 高光改善 / 退化 |
| --- | ---: | ---: | ---: | ---: |
| 原三组，32° 斜视平面 | 6 | 33.44% | 7.30% | 6 / 0 |
| 新八组，32° 斜视平面 | 16 | 36.39% | 12.53% | 16 / 0 |
| 上述 22 条，改为 256 点 | 22 | 36.43% | 11.72% | 22 / 0 |
| 金属环、水瓶和反向光平面 | 44 | −0.22% | −1.03% | 19 / 25 |
| 全部标准轨迹，每像素 64 点 | 66 | 8.90% | 1.84% | 41 / 25 |
| 另外四个灯光角度，4× 斜视 | 44 | 11.26% | 4.54% | 31 / 13 |

32° 斜视的 22 条轨迹相对 **vMF** 也全部改善，平均高光误差降低 18.28%。换成其他条件后，旧方案仍有优势。标准轨迹中最差的是 stacked_stone_wall 在 −148°、4× 过滤时，高光误差增加 9.69%。另测的 −90°、−50°、105°、135° 中，synthetic_wood 在 105° 时误差增加 15.75%。因此角度拟合只作为显式选项，使用之前建议检查目标灯光与相机。

## 独立计时

点击 **测量绘制耗时**。每种材质单独绘制 960 × 540 的 RGBA8 画面，着色器编译时去掉分屏、另一侧材质采样和速度输出。保留几何、深度、直接光照与颜色映射。关闭环境反射、时序抗锯齿和误差积分。预热 4 对，交替左右顺序采集 24 对相同姿态，导出逐对毫秒数、中位数与按最近秩取的 P95。

- 支持 `EXT_disjoint_timer_query_webgl2` 时分别查询两次绘制的执行时间。异步等待期间若计时失效，丢弃整对后在相同姿态复测。持续异常、计时超时或切到后台会中止本轮。
- 无此扩展时，使用 CPU 墙钟测量一次提交和单像素同步读回，报告 `sync_ms` 并将 `gpu_ms` 留空。它包含浏览器、驱动和读回的成本。两类时间不能直接比较。
- 本次本地和 CI 使用软件渲染。设备查询流程另有模拟异常测试。尚无物理显卡测量，不能据此给出硬件帧率或额外着色成本。

导出计时后可用 `python3 bench/timing_report.py bGlint-timing.json` 独立复验配对顺序、相机路径和统计值。加 `--require-device-timer` 会拒绝 CPU 同步结果、通用的隐藏设备名和已识别的软件渲染器。设备字符串只能用于初筛，无法证明实际硬件型号。

仓库附有[软件渲染下的同步计时示例](v09/software-timing.json)，可用 `python3 bench/timing_report.py docs/v09/software-timing.json` 检查报告格式和统计值。

### 固定镜头复测

在安装了 Playwright 和 Chrome 或 Chromium 的电脑上，使用本机构建或随包提供的可信 HTML。脚本会新建隔离的离线浏览器会话，在该进程中启用 WebGL 开发者扩展，保留默认的硬件选择。也可以用 `--chromium` 指定浏览器可执行文件。运行时保持窗口在前台。

```sh
python3 bench/measure_timing.py out/bGlint.html out/device.json
python3 bench/timing_report.py out/device.json --require-device-timer
```

[脚本](../bench/measure_timing.py)使用内置 1K 石质地面、斜视平面、4× 各向异性、32° 灯光，左侧单层推荐，右侧角度拟合。会记录浏览器版本，检查渲染器、输入、两侧算法、配对顺序和统计结果。若缺少扩展、无法读取设备名称，或检测到常见的软件渲染器，就不写入结果。输出文件须使用新名称。

`--software-test` 在 Chromium 的 SwiftShader 上运行同一组 WebGL 计时查询，验证读回流程并检查硬件筛选器能否拒绝这份报告。CI 使用这个模式。即使软件渲染器能返回查询值，这些结果也不能用于推断显卡性能。

## 重跑

先按[构建说明](dual.md#studio-build)生成 HTML 与本机 CLI。每次烘焙使用新目录。第一步允许下载 CC0 测试贴图，已有全部输入时可省去 `--download`。后两轮浏览器测量复用同一批 KTX2，在离线 Chromium 上运行。需要 Playwright 以及支持 4× 各向异性过滤的 WebGL 2 实现。

```sh
python3 bench/directional.py out/bakes --cli build/bglint --materials out/materials --download --jobs 4
python3 bench/directional.py out/bakes --html out/bGlint.html --out out/angles.csv --dense
python3 bench/directional.py out/bakes --html out/bGlint.html --out out/sweep.csv --sweep
python3 bench/directional_report.py out
python3 bench/directional_report.py docs/v09 --legacy docs/v08/scene.csv
```

汇总脚本只依赖 Python 标准库。最后一条命令还会逐项核对仓库中的历史记录。不同设备和过滤实现可能给出不同的绝对值。
