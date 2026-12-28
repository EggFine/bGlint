# bGlint 2.4 · 试用说明

这是 2.4 版的历史流程。2.8 的设备用例和后续试用记录已更新，请按[当前说明](../v28/README.md)操作。

建议先拿一张高光明显的贴图，在目标项目里比较常规单层和可选径向方案。
遇到移动光源时，优先检查帧间误差。新验证集中，2.0 策略有 3 条轨迹的
帧间误差增加超过 1%。[候选方案](../v22/README.md)有 9 条轨迹至少
一项超限，版本 2.4 沿用 2.0 策略。没有更换默认方法、着色器或通道布局。

## 本地试用

1. 解压对应系统的 SDK。CLI 在 `bin`，示例贴图在 `examples`。
   Windows 可用 `bin/bglint.exe`。在空目录输出，已存在的文件不会覆盖。
2. 用下方命令导出两份同源的 KTX2。Studio 可以直接离线烘焙，
   用「材质诊断与格式建议」检查预检、两组投票、风险数与最差采样位置。
   在「3D 场景」用「反向扫光」和「查看帧间误差图」比较两种布局。
3. 用 `viewer.html` 打开单份未压缩结果，检查灯光、整数 LOD 与跨级过渡。
   也可在源码目录运行 `python tools/runtime.py viewer.html` 生成同一页面。
   如果浏览器禁止打开本地文件，使用 Studio 包内的 `python open_studio.py`
   启动本机工作台，或按组织允许的方式托管静态查看器。
4. 只有运行时已支持对应解码器时才切换材质。在实际场景对照运动镜头、
   原生过滤倍率和渲染预算。Blender 资产仅供查看指定层的近似结果。

```sh
bin/bglint examples/normal.png examples/roughness.png --method auto --max-layers 1 --json -o single.ktx2
bin/bglint examples/normal.png examples/roughness.png --method guarded --json -o checked.ktx2
python bin/bglint_batch.py examples/batch.json --out batch-a
python bin/bglint_batch.py examples/batch.json --previous batch-a --out batch-b
```

| JSON layout | 对应着色器 | 贴图 |
|---|---|---|
| single-xyz-r-v1 | glintSingle | RGB 法线，A 粗糙度 |
| radial-xyz-peak-v1 | glintRadial | RGB 方向和长度，A 峰值粗糙度 |
| ellipse-xyz-r-q-v1 | glintEllipse | 两层数组，第二层存双角方向场 |

## 最小工程、升级与回滚

SDK 使用 CMake 3.24 及 C++23。将 SDK 解压到单独目录，以下命令在其根目录执行。
源码安装后也可从 `share/bGlint/examples/minimal` 构建同一工程。

```sh
cmake -S examples/minimal -B example-build -DCMAKE_PREFIX_PATH=/absolute/path/to/sdk
cmake --build example-build --config Release
ctest --test-dir example-build -C Release --output-on-failure
```

* 保留旧 CLI、导入报告、纹理和着色器组合。升级时先选新输出目录，
  再按新报告中的布局绑定解码器，确认后切换项目引用。CLI 哈希变更会触发重建。
* 若画面或预算退化，恢复旧目录与配套着色器，或重烘为 `auto --max-layers 1`
  并使用 `glintSingle`。禁止把径向文件直接当普通法线使用。
* [批处理](../batch.md)以新目录发布。失败时原目录可继续用。
  [18 种旧配置的 22 份有效载荷](compatibility.csv)与 2.0 一致。
  `--guard-study` 仅在 guarded JSON 报告增加研究记录，导出仍采用原策略。

## 物理设备验证

[采集规范](../v21/README.md)。集显和独显各跑一轮完整矩阵，每个组合最少启动三次。
Studio 试用包包含两组已固定哈希的 1K 对照贴图。离线前准备 Python 3.11+、
Playwright 和 Chromium。命令中的驱动与电源模式由操作者据实填写。
程序仅在本地生成原始 JSON 和 summary.json。软件设备与缺失条件会被排除。
原始计时文件含设备与环境元数据，不应当作匿名诊断发送。

```sh
python bench/device_matrix.py bGlint.html examples device-run --device-class integrated --driver "$DRIVER" --power "$POWER"
```

## 自愿试用与隐私

不自动提交任何数据。正常烘焙不需要登记。Studio 的「保存本地诊断 JSON」
只记录格式版本、软件版本、是否选径向、两组投票、两项风险计数和两组汇总误差。
它不包含文件名、贴图、哈希、UV、时间、设备或用户标识。原始导出、批处理报告、
浏览器计时 JSON 与小型诊断字段不同，请勿混传。

试用记录为另一项独立选择。仅在自愿同意时在本机生成，交给其他人前自行复查。
不收取私有贴图、项目名和自由文本。字段包括版本、UTC 日期、随机团队代号、
随机事件代号、同意标记、结果和障碍分类、新素材与主动复用声明、材质总数、
新建数、复用数、guarded 及径向数量。代号能关联多次记录，请妥善保管。
若撤回同意，应删除当地及接收方对应代号的记录并重新汇总。

```sh
python bin/bglint_trial.py export first.json --version 2.4.0 --outcome used --report batch-a/report.json --consent
python bin/bglint_trial.py export failure.json --version 2.4.0 --outcome failed --obstacle shaders --consent
```

只有确实由团队主动决定使用第二批不同素材时，才生成如下后续记录。
改动原贴图、重复构建、测试夹具、下载次数均不计入。放弃时用 abandoned，
在 obstacle 中选择最主要的原因。正式试用前由所有者确定范围和授权。

```sh
python bin/bglint_trial.py export second.json --version 2.4.0 --outcome used --report new-assets/report.json --previous first.json --new-batch --voluntary --consent
python bin/bglint_trial.py summary first.json second.json --reviewed reviewed.txt
```

项目方独立核实每个团队的首次使用、授权范围和后续素材更换声明，每个团队
只登记一个随机代号，逐行写入本地 reviewed.txt。工具不能独立证明声明真伪。
未经核实的记录单列。仅在至少三个独立团队完成首批使用，至少两个团队
在相隔 14 个 UTC 日历日后主动复用时达标。遇到重复事件直接报错。
对障碍先看分类频次，再复现使用路径并核对收益。当前没有经同意的团队数据，
不能判断最高频的阻碍或外部需求。

## 权属与分发状态

当前历史提交只显示一个作者标识 EggFine。记录不能证明完整权属。
已核对 LodePNG、示例网格、素材清单及第三方声明，详见
[THIRD_PARTY](../../THIRD_PARTY.md) 和 [Studio 声明](../../web/NOTICES.md)。
项目主许可证和对外试用范围待所有者决定。此版本供项目方本地验证，
尚未以新的开源许可证正式分发。
