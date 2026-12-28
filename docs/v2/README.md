# bGlint 2.0 · 材质验证与迁移

默认 `fit` 与 `auto` 保持原行为。新增的 guarded 按材质选一次解码方式。若运行时只支持普通法线贴图，可继续使用 `--method auto --max-layers 1`。若运行时支持两套单层解码器，可用下面的命令。请随纹理保存 JSON。

```sh
build/bglint examples/normal.png examples/roughness.png --method guarded --json -o surface.ktx2 > surface.json
build/bglint examples/normal.png examples/roughness.png --method ellipse --json -o brush.ktx2 > brush.json
build/bglint examples/normal.png examples/roughness.png --method auto --format bc7 --perceptual --json -o block.ktx2 > block.json
build/bglint_ibl examples/normal.png examples/roughness.png sky.hdr 4096 --select sky.ktx2
python3 web/validation.py study.html
```

## 1.1 · 按材质回退

先在普通单层里选出基准，再与[径向拟合](../radial.md)对照。评估量化数据的跨级过滤，比较高光对数误差与相邻采样残差。
两组不同方位、观察角和 UV 的采样分别要求平均相对高光与移动误差均改善。共 96 个组合，每个组合 64 对移动采样，覆盖两个过滤宽度和三个层级。
计算相对误差时基准的分母下限为 0.001。高光增加超过 5% 或移动增加超过 8% 视为风险。96 组中最多允许 6 组，旧预检 16 组中最多允许 2 组。还要求两项全局均值改善，其中高光绝对降幅超过 0.000001。
阈值是筛选经验值，实际镜头仍可能退化。schema 5 的 layout 为 single-xyz-r-v1 时使用 glintSingle，为 radial-xyz-peak-v1 时使用 glintRadial。两个布局均为单层 RGBA8。

**[事先固定的标准](protocol.md)**　对照 1.0 单层 auto，表中正的降幅表示改善。先求各轨迹的误差均值，再计算两组均值的比值。最差一列记录误差增加量。三个数据集按各自镜头分别统计。

| 数据集 | 轨迹 | 使用径向 | 高光降幅 | 帧间降幅 | 最差高光增加 | 全用径向时最差增加 |
|---|---:|---:|---:|---:|---:|---:|
| [标准](../v10/radial.csv) | 66 | 6 / 11 | 6.645% | 2.605% | 0.406% | 0.406% |
| [旧留出](../v10/held.csv) | 80 | 2 / 8 | 1.445% | 0.574% | 0.042% | 14.582% |
| [新增验证](fresh.csv) | 80 | 4 / 8 | 2.763% | 1.572% | 0.113% | 0.113% |

更保守的选择牺牲了部分平均收益。直接用径向时，标准组和新增组的高光降幅分别为 10.691% 和 3.848%。旧留出组中 exterior_wall_cladding_03 的最差情况促成了对回退策略的研究。仅新增的 8 种材质在本轮筛选设计中留出。此前两组复用 1.0 的实测轨迹，按[本次实际选择](choices.csv)取对应结果。新增组将导出与候选逐字节对照，再在同一套 WebGL 镜头里复测。共 27 种材质、226 条轨迹，采用 guarded 后高光误差平均降低 4.321%，帧间误差平均降低 1.751%。有 8 条轨迹高光误差增加、10 条帧间误差增加，两项均无超过 1% 的退化。合并值对轨迹等权，各数据集的轨迹数量不同。样本有限。

```sh
python3 bench/guard_report.py
python3 bench/guarded.py --help
```

## 1.2 · 各向异性 GGX

`bakeAnisotropic` 和 `--method ellipse` 生成两层 RGBA8。第一层 XYZ 法线、A 感知粗糙度。第二层 RG 是 128 + 127 s (cos 2θ, sin 2θ)，B 为 0，A 为 255。双角编码让相反的主轴等价，过滤后向量变短时回到各向同性。沿主轴的斜率宽度乘 3 的 s 次方，垂直方向除以相同系数，裁到有效区间。切平面二阶矩提出主轴，量化后用 16 个 GGX 响应方向选择强度，允许退回零。只从法线和粗糙度拟合，不能恢复输入没有记录的拉丝信息。
使用 glintEllipse 或 glintEllipseLod，视线和光线为切线空间单位向量。额外一次纹理读取，存储约翻倍。
[四种旋转下的合成刻槽](../../tests/ellipse.cpp)共 384 个独立方向，高光对数均方根误差从 0.207693 降至 0.100013。环境光下有反例。

## 1.3 · 压缩后复核

仅压缩 auto 可加 `--perceptual`，与 `--feedback` 互斥。对每个块比较 5 个单层候选和一次反馈编码，在边界和内部采样 20 对位移点，考虑相邻级。独立全纹理复核覆盖 LOD 0 至 3.8，因此只改第 1 至 4 级。
整组失败后逐级尝试。最终选中方法必须相同，风险方向数、高光和运动误差均不可增加，至少一项误差改善。
初次[反馈](block-control.csv)、[源积分](block-footprint.csv)和[六候选](block-six.csv)实验均未通过整组复核。
[逐级复核](block-levels.csv)的 8 组中有 4 组采用部分结果，另 4 组沿用原编码。最大高光降幅 8.85%，来自 exterior_wall_cladding_03 的 BC5 + BC7。报告中 proposed_blocks 和 applied_blocks 分别表示提议数和采用数。局部目标不代表整图质量，复核误差也不能替代独立轨迹观测。
复现可用 `python3 bench/perceptual.py build/bglint material-directory new.csv`，需 Khronos ktx 命令和对应的 1K PNG。

## 1.4 · 环境光与能量

`bglint_ibl ... --select` 输入经纬展开的 Radiance HDR。分别对单层、径向和各向异性解码做积分，F0 为 0.9。最多四个 mip，每级最多 3×3 位置，原图每个覆盖区取 4×4 分层样本。前三个视角选择至少改善 1% 的 RGB 对数误差且相对能量偏差最多增加 0.01 的候选。另三个视角可因误差增加或偏差超限否决结果。它们参与了回退，不能视为外部验证。
[两张全景、两种材质、两种采样预算](environment.csv)共 8 次，Venice Sunset 的波纹在 512 和 4096 样本下采用径向，其余 6 次保留单层。两次各向异性候选均被否决。白环境积分和中性轴一致性见[测试](../../tests/ibl.cpp)。[HDR 输入与来源](../ibl.md)。
复测命令为 `python3 bench/environment_select.py build/bglint_ibl panorama-directory new.csv`。

## 1.5 至 2.0 · 集成

- [1.5 Vulkan 和 1.8 WebGPU](../compute.md) 提供可选计算路径。4K 和 8K 实测使用 CPU 软件设备。尚无物理显卡的吞吐、显存或驱动结论。
- 1.6 Studio 的“材质诊断与格式建议”展示 96 组比较。点击色块可看角度、层级以及该组中径向误差最大采样点的位置。压缩预算按钮实际编码两种格式，当双图的两项误差均降低超过 1% 时才推荐双图。
- [1.7 批量增量输出](../batch.md) 提供前一版成品复用、缓存限额和损坏重算。
- [1.8 Blender](../blender.md) 能把指定层导入材质节点。已在 4.3.2 上渲染并重开三种资产。实际项目采用率尚未验证。
- [1.9 图集](../atlas.md) 支持有界多点采样。单线程与四线程的输出可用 `python3 tests/stability.py build/bglint` 检查。
- 2.0 更新 [SDK](../sdk.md) 主版本和离线报告。升级工程的 find_package 版本，重新编译链接。[18 种旧配置共 22 个文件](compatibility.csv)在同一 Linux 工具链上与 1.0 的格式、尺寸、描述符与每级纹理载荷一致，容器版本元数据除外。

```sh
python3 bench/compatibility.py /path/to/1.0/bglint build/bglint new.csv --since-1
```

### 最终构建复核

使用从源码包重建的 2.0 CLI 再次烘焙 [27 种材质](replay.csv)。对照产生选择表的原始产物，
2,592 组诊断数据和 297 层纹理有效载荷全部一致。重放时使用两线程，KTX2 按级别比较，忽略写入器版本。
在 Chromium 禁用 WebGL、页面加载后断网的条件下，Studio 完成了 2048×2048 程序波纹烘焙。
导出的 12 级各向异性文件为 44,739,748 字节，与同一输入的原生结果逐字节相同。
此项检查只验证所测输入和浏览器环境，较大的材质需要预留充足的进程内存。
