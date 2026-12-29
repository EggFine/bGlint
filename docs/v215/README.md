# 2.15 · 增加邻近光照约束的单层拟合

**停止这条试验路线，保留原策略。** 在 24 种开发材质、288 条轨迹上，4 条超过逐项 1% 限制。即使每种材质都能事先选到高光误差最低的合规文件，整组 H 降幅也只有 **0.0659%**，所需降幅为 **2.8475%**。两者均以同组原常规单层为分母。依据[预设停止条件](protocol.md)，未继续拟合选择规则、复试第二个历史组或打开新的独立样本。生产 CLI、SDK 和 Studio 没有新增烘焙选项。

## 结果

[全部测量](measures.csv) · [按材质汇总](materials.csv) · [判定与最差轨迹](result.json)

| 方案 | 合并 H | 合并 T | 相对单层 H 降幅 | 相对单层 T 降幅 |
|---|---:|---:|---:|---:|
| 常规单层 | 3.417437 | 2.783627 | 基准 | 基准 |
| 原 guarded | 3.353663 | 2.769230 | 1.8661% | 0.5172% |
| 全部采用候选，含四条超限 | 3.408565 | 2.769809 | 0.2596% | 0.4964% |
| 事后按整张择优，满足逐条限制 | 3.415185 | 2.781277 | 0.0659% | 0.0844% |

目标是 H 比原 guarded 再低至少 1%，T 不增加，所有轨迹都需合格。22 种材质上候选全程合规，其中 13 种可降低合并 H。事后最优组合的 H 比原 guarded 高 1.8345%，对应 T 高 0.4350%。这对已经写出的两份单层文件给出明确的限制，未证明其他拟合方法或新材质也存在相同限制。

### 哪些轨迹失败了

| 材质 | 轨迹 | 单层 H | 候选 H | 单层 T | 候选 T |
|---|---|---:|---:|---:|---:|
| checkered_pavement_tiles | camera-flat | 0.00162834 | 0.00170702 | 0.00218978 | 0.00219928 |
| romantic_veneer | camera-flat | 0.00281837 | 0.00355836 | 0.00387615 | 0.00400985 |
| romantic_veneer | joint-flat | 0.00231702 | 0.00307053 | 0.00291970 | 0.00295698 |
| romantic_veneer | joint-bottle | 0.00668045 | 0.00774989 | 0.00795105 | 0.00892339 |

固定镜头扫光的 96 条都在逐条上限内。四次超限均有相机运动，原自动单层都选择了 vMF。最大的高光增幅为 32.52%，最大的帧间增幅为 12.23%，出现在不同的联动轨迹。两种材质各自的整组 H 都下降了，这正是保留逐条检查的原因。该对照比较整个烘焙结果，不能把每项差异单独归因于附加的角度项。

## CPU 成本

Linux x86-64，GCC 14.2，Release，四线程。在其他本地验证结束后独立计时。1K 取 forest_ground_05，4K 为固定程序纹理。每档预热一对，再交替测量五对。从启动进程计至写完 KTX2 并退出，包括 PNG 解码。计时外逐个通过 KTX 4.4.2 严格验证和各级字节核对，重复运行文件摘要一致。RSS 取测量轮次的最高值。预算为耗时中位数不超过 joint 的 2 倍，峰值 RSS 不超过 1.5 倍。

| 原始记录 | joint 秒 | 候选秒 | 时间比 | joint 峰值 KiB | 候选峰值 KiB | 内存比 | 成本达标 |
|---|---:|---:|---:|---:|---:|---:|---|
| [1K](cost1024.json) | 2.167 | 2.322 | 1.072 | 53,924 | 62,208 | 1.154 | 是 |
| [4K](cost4096.json) | 38.465 | 40.540 | 1.054 | 832,276 | 963,468 | 1.158 | 是 |

另对完整 guarded 工作流各做一次同机同线程测量。1K 用时 3.126 秒，峰值 84,324 KiB，候选中位耗时约为它的 0.743 倍。4K 用时 49.256 秒，峰值 1,269,132 KiB，候选中位耗时约为它的 0.823 倍。这两次仅作量级参考。云端 CPU 的绝对时间会随机器负载变化，不能用它推断物理 GPU 的绘制成本。

## 这次实际比较了什么

在[预先固定的试验](protocol.md)中，沿用 `joint` 的 24 个曝光条件。最后 8 个斜视方向各增加一盏在切线空间绕 Z 轴转动 16° 的光源，镜头、过滤位置、权重和纹理层级都不变。设 e 为预测减参考的对数响应残差。在原 24 项残差平方和上增加 8 个相邻残差差值的平方，各项权重为 1。对两个均值而言，附加项权重为 1/3。对光源跨越表面明暗边界的情况，暗端仍保留参考残差。没有对第二个权重或间隔试验。

候选由 CPU 生成，保持第零级、线性 RGBA8 和完整 mip 链，沿用原来的 3° 上限。检查的是写出并重新加载的 KTX2。每一对的两路都使用 `glintSingle`，不增加运行时采样、历史帧或额外纹理。研究程序使用两个不同的常规采样槽，`left` 是原自动单层选择，`right` 记录承载候选的槽名，实际算法与解码器见原始报告的 `arms` 和 `decoders`。项目复核入口仍固定比较常规单层和径向。

[输入及文件绑定](bindings.json)包括 24 对 PNG 摘要、单层和试验文件摘要、候选工具、Studio 和浏览器身份。测量在 Chromium 156.0.8078.79、SwiftShader WebGL 2、192 × 108 下完成，关闭 TAA。每条 12 姿态，按有效覆盖像素和重叠像素各自求均方根。[原轨迹](../v26/paths.json)和[旧读数](../v26/measures.csv)决定比较范围，包含移动相机、移动灯光和联动。每种材质使用一张完整贴图。

[逐条表](measures.csv)中的 H 为高光误差，T 为相邻帧同屏幕位置的残差差分误差，两者越小越好。任意一项超过原单层的 1.01 倍即超限。若原值为零，候选也须为零。合并时把各条轨迹的误差相加，再计算相对降幅。[逐材质表](materials.csv)只对 12 条都合格的材质允许改用候选，并仅在该材质 H 之和更低时才采用。因此各材质都取到了可行的最小 H，整组相加给出收益上限。T 是同一组合的读数。该上限使用了所有验收结果，不能用作实际部署的选择规则。

## 复现步骤

候选和测量程序来自 [2.15 源码 b694f41](https://github.com/EggFine/bGlint/tree/b694f41682f84616599fa614431caf2a8e4bac9b)。按 [2.6 说明](../v26/README.md)准备 `inputs` 和原始 `bakes26`，并在该版本构建 `Studio215.html`。研究文件由写入器记录版本，需使用相同版本才可核对整个文件摘要。默认构建不生成研究工具，安装包不安装研究入口。

```sh
cmake -S . -B trial -DCMAKE_BUILD_TYPE=Release -DBGLINT_SWEEP_TRIAL=ON
cmake --build trial --target bglint bglint_sweep_trial bglint_sweep_tests --parallel 4
ctest --test-dir trial -R sweep_solver --output-on-failure
python bench/sweep_bakes.py trial/bglint_sweep_trial inputs bakes26 angular
python bench/sweep_compare.py Studio215.html bakes26 angular quality --chromium /path/to/chromium
```

回到 2.16 源码根目录，把上述程序和数据路径换成实际位置。首行仅用 Python 标准库即可从附件的 `quality` 重算表格。其余步骤需要上面的研究程序、2.12 CLI、Khronos KTX 工具和 Pillow。调整路径后在空闲 Linux 机器上单独运行计时。最后一行复算本仓库记录的结果，使用仓库内的逐条表和成本原始数据。

```sh
python bench/sweep_result.py --raw quality --out recomputed
python bench/sweep_controls.py trial/bglint_sweep_trial trial/bglint old212/bin/bglint inputs controls.json
python bench/compute.py generated --inputs-only
python bench/sweep_cost.py trial/bglint_sweep_trial trial/bglint inputs generated cost
python bench/sweep_result.py
```

[数值测试](../../tests/sweep_solver.cpp)覆盖 800 次有限差分、40 次跨越明暗边界以及 12 条含一维、奇数尺寸、恒定方向、重复接缝、跨层采样和量化的纹理链。[文件对照](controls.json)核对示例与 1K 实材质的零权重和原 `joint` 完整文件相同，非零权重一线程与四线程结果相同。对 `fit`、`auto`、`guarded` 和 `joint` 分别与 2.12 比较描述和全部层级的有效载荷。
