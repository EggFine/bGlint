# 0.7 · 压缩后重新评估

适用于正半球切线法线与对应的感知粗糙度。保持线性纹理、重复寻址与原有 Mipmap。以下路径都必须是新文件。

```sh
build/bglint examples/normal.png examples/roughness.png --method auto --format bc7 -o packed.ktx2 --json
build/bglint examples/normal.png examples/roughness.png --method auto --format bc5-bc7 -o normal.ktx2 --roughness-output rough.ktx2 --json
```

| 布局 | 存储与采样 | 1K 整链字节数 |
| --- | --- | ---: |
| 默认 RGBA8 | RGB 还原法线并归一化，A 为粗糙度 | 5,592,868 |
| bc7 | 同上，用 glintSingle | 1,398,544 |
| bc5-bc7 | 第一张 RG 存法线 XY，第二张取 G 作粗糙度，用 glintPair | 2,797,104 |

双贴图是同一个单峰材质。先分别过滤两张图，再从 XY 还原正 Z。BC7 粗糙度各分量都重复同一值，不保留金属度或遮蔽，也不作透明度使用。新布局均不支持双峰、旧版选择策略或拆分阈值。双文件输出时第二个文件写入失败会清理本次新建的第一个文件。进程中断或文件系统错误可能留下部分输出。Studio 在独立 Worker 内重新压缩，原有未压缩结果可继续导出。

## 实现

[编码器](../src/blocks.cpp)直接处理 4×4 块，边缘不足时重复末行与末列。BC5 的每个通道同时评估 8 级与带显式极值的 6 级端点模式。BC7 使用 mode 6，通过块内最远样本初始化，轮换拟合索引和端点，对端点共享的低位分别枚举，按索引零的高位翻转端点。仅实现线性 UNORM 与 BC7 mode 6。没有覆盖全部 BC7 分区和模式，多个独立通道的细节可能被迫沿同一条直线变化。若需要保留法线与粗糙度的独立变化，优先评估双贴图。

[C++ API](../include/bglint/compress.hpp) 的 `bakeCompressed` 默认自动比较，`CompressionOptions::method` 可指定某个固定单层算法。CLI 仍默认 fit，需显式传入 `--method auto` 启用选择。每级按行保存 16 字节块。返回结果和 schema 2 JSON 含压缩前单层选择 `before_compression`、实际输出 `selected`、解码后的 `assessment`、反馈尝试与采纳标志。固定方法只执行编码，不含评估。

[评估器](../src/compress.cpp)复用一次压缩后的第零级，分别压缩、解码五组缩小层，再按 [0.6 同一套方向与筛选阈值](guard.md) 评估。参考始终来自未压缩第零级，基准为同一布局压缩后的 vMF。BC5 的 CPU 参考使用整数插值，硬件采样精度可能不同。不能将 BC7 和双贴图的误差降幅直接互相比作绝对画质。

## 二次编码实验

传入 `--feedback` 或勾选工作台内的实验选项。对通过筛选的非 vMF 候选，在每个缩小层计算量化目标与解码值的差，截断至 ±12 后以一半步长补偿，再重新拟合全块。仅在仍然入选、两项探针均值不增加且总和严格降低时保留。第零级与对照不动。该步骤默认关闭，因为探针的微小改善可能伴随独立镜头的退化。

## 独立解码评测

在 0.6 另取的 12 组材质上加入蓝色金属板、棕色皮革、金属板 02 和木桌四个压力样例。每种布局各 16 组、64 条轨迹。每个文件通过 Khronos KTX 4.4.2 严格校验，再用 Pillow 13 的 BCn 解码器独立读取。采用 0.6 相同的 CPU 直射 GGX 轨迹，参考为未压缩原始层。各行是轨迹误差均值之比计算的降幅。选材偏重已知的困难样例。

| 自动模式 | 相对同格式 vMF 高光 / 帧间 | 相对先选后压高光 / 帧间 | 高光改善 / 持平 / 退化（对 vMF） |
| --- | ---: | ---: | ---: |
| BC5 + BC7 | 13.378% / 5.802% | 0.138% / 0.040% | 34 / 28 / 2 |
| BC7 | 9.422% / 2.796% | 0.050% / 0.007% | 34 / 28 / 2 |

[默认结果](v07/blocks.csv)中双贴图仅改变 1 组选择，单图改变 3 组。重新选择带来的平均收益很小，BC7 相对先选后压有 10 条轨迹高光误差上升，最坏 3.39%。[开启反馈](v07/feedback.csv)仅在裂纹混凝土双贴图上采纳二次编码，四条独立镜头高光误差均增加，最多约 1.03%。两套记录复用未发生改变的文件及镜头测量，对发生改变的材质单独重跑。需要严格复现既有选择时可在压缩命令中显式指定原先的方法。

```sh
python3 -m pip install numpy Pillow
python3 tests/independent.py build/bglint_block_tests
python3 bench/compression.py out/blocks --cli build/bglint --materials out/materials --download --jobs 4
python3 bench/compression.py out/trial --cli build/bglint --materials out/materials --jobs 4 --feedback
python3 bench/block_report.py out/blocks/blocks.csv
python3 bench/block_report.py docs/v07/feedback.csv
```

## 0.11 · 角度拟合和径向拟合

```sh
build/bglint examples/normal.png examples/roughness.png --method radial --format bc7 -o r.ktx2 --json
build/bglint examples/normal.png examples/roughness.png --method directional --format bc5-bc7 -o xy.ktx2 --roughness-output zw.ktx2 --json
```

两种方法都支持上面两种格式。始终禁用 sRGB 和预乘。BC7 单贴图沿用原四通道及原着色器。双贴图需要用对应的 `glintRadialPair` 或 `glintDirectionalPair`，显式层级用 PairLod。第一张 BC5 存储四通道数据的 XY，第二张 BC7 将 ZW 复制为 ZWZW，采样其 RG。径向拟合的 XY 来自带长度信息的法线。在读到第二张的 Z 之前不得归一化。两个文件不可和普通 BC5 法线 + BC7 粗糙度混用。KTXwriter 标记分别指明方法、平面与编码。

在 Studio 的 GPU 块压缩区选择拟合方式。SDK 调用 `compressAngles`，输出用 `decodeAngleBlocks` 检查。JSON 的 `angular_method` 指定着色器，`selected` 标记峰值来源。每块先编码一次，解码后把各通道误差的一半反向补入输入，幅度最多 8 个码值。再次编码并解码，在 7 个视照方向上比较对数响应残差平方和，加 0.01 倍归一化通道误差平方和。只保留严格更优的块。这个局部评分包含边缘复制的纹素，不保证三线性过滤后的每条轨迹都变好。普通自动模式的可选二次编码仍用独立的选择流程。

运行 `python3 bench/angle_blocks.py build/bglint out/materials out/blocks` 可在 3 组 1K 材质上复测，输入复用[径向实验](radial.md)的原始目录。

### 角度布局的压缩验证

[12 组 1024² 输出](v11/blocks.csv)覆盖两种角度布局、三种材质和两种存储格式，
均通过 KTX2 校验。按格式累加所有块的解码后局部损失，再计算相对降幅。
BC7 替换了 219,238 个块，损失降低 9.93%。BC5 + BC7 替换了 154,828 个块，
损失降低 29.86%。这是编码器对七个探测方向和通道偏差的局部评分，
无法直接推断屏幕误差、时间稳定性或 GPU 耗时。复测入口见
[`angle_blocks.py`](../bench/angle_blocks.py)。
