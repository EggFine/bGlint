# bGlint 2.8 · 使用与验收

在 3D 场景中先选与项目接近的几何形状、平铺和过滤倍率。点击「径向移镜」「径向扫光」或「移镜＋扫光」，比较单层推荐与径向结果。测量关闭历史累积，只比较直接光照。选「查看帧间误差图」会跳到误差增量最大的帧对。橙色表示右侧误差较大。

* **合入前**　遇到超限或证据不足，优先导出常规单层并绑定 glintSingle。径向文件需绑定 glintRadial。在整个材质上固定纹理和解码器。查看器、引擎和着色器都应使用线性 UNORM、原有完整 mip 链和匹配的寻址模式。
* **项目轨迹**　先重置镜头，再旋转或更换灯光方向。测量后点「保存轨迹」。更改缩放后需要先恢复标准镜头距离。点「载入项目轨迹」选择 JSON 并复核。批处理重用相同文件。见[诊断原理](../v25/README.md)及[复核命令和实验结论](../v26/README.md)。
* **离线报告**　在「材质实测」中按运动类型切换，展开每种材质的 12 条独立轨迹。向下查看 9 条旧失败样例的 36 组复测及对照代价。「历史验证」中保留了旧版数据。可单独运行 `python web/motion_report.py motion.html` 生成自包含网页。
* **升级**　保留旧 SDK、着色器和上次成功的目录。在新目录构建，确认纹理和解码器再切换项目引用。新可执行文件会使烘焙缓存失效。旧版 fit、auto、guarded 行为及布局均保留。[C++ 集成](../sdk.md)和[最小工程](../../examples/minimal)可独立构建。

## 离线操作

在已解压的 SDK 根目录执行以下命令，另将 Studio 的 bGlint.html 放在根目录。Windows 的可执行文件为 bin/bglint.exe。源码目录的 Python 工具在 tools，批处理命令另加 `--cli build/bglint`。复核需要安装 Playwright 和 Chromium。按本机情况替换浏览器路径。

```sh
python bin/bglint_batch.py examples/verify.json --out pairs
python bin/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --chromium /path/to/chromium --out review
```

先打开 review/report.html 查看结果。需要在流水线中拦截时显式加 `--policy block`，并选新目录。超限或证据不足时，返回 2，只写报告。需要手动回退时使用以下命令。将 waves 换成实际材质名，或用引号括住星号选择全部。每次发布都核对 release/layouts.json。

```sh
python bin/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --chromium /path/to/chromium --out checked --previous review --policy block --single waves
```

## 复核结论

在 24 种新材质上，锁定的试验规则把原有 9 种径向选择全部回退，合并高光误差比原策略高 1.90%。未采用新策略。不同项目可保留自己的轨迹或手动回退。不能将单条轨迹通过解释为全局安全。[设备流程](../v27/README.md)要求分别收集物理集显、物理独显证据。

## 2.8.0 验收记录

| 项目 | 结果 | 证据 |
|---|---|---|
| 旧版 guarded 复算 | 27 种材质，每种 96 个探针，选择和检查值一致。297 层纹理有效载荷逐字节一致 | [分材质结果](replay.csv) |
| 旧版格式 | 分别对照 2.0 和 2.4。18 种配置、22 份输出的格式描述及各层数据一致。文件中的写入程序版本会变化 | [对照 2.0](compatibility.csv) · [对照 2.4](since24.csv) |
| 批处理 | 两套各 50 种 1K 材质均用 guarded 成对构建，另测 4K。独立核对增量重建和镜头变化 | [烘焙](../v26/imports.csv) · [运动复核](../v26/motion.csv) · [4K 复测](../v26/4k.json) |
| 设备 | 27 次独立启动，108 对预热、648 对正式计时。软件结果全部排除在实机预算之外 | [软件对照](../v27/control.json) |
| 外部使用 | 无已确认的外部记录，尚无法判断复用意愿 | [空记录汇总](trials.json) · [参与说明](participant.md) |

在源码根目录运行 `python tests/evidence28.py` 可离线核对已提交的表格、判断和设备报告。另有原始证据包时，解压后用 `python tests/evidence28.py --evidence /path/to/bGlint-2.8.0-evidence` 复算每条轨迹及复核缓存。两项操作均无需浏览器。源码中的 `bench/compatibility.py` 可在同一工具链上对照两个版本的 CLI。

如需复算历史表格，可将同一工具链构建的 2.0、2.4 和 2.8 CLI 分别放在 local/ 下。在源码根目录运行以下命令，参数中的目录均为新目录。第一条会按清单下载缺失的公开样例并验证摘要，已有全部 PNG 时省略 `--download`。

```sh
python bench/guarded.py bakes20 stats20 --cli local/bglint20 --materials inputs --download
python bench/guarded.py bakes28 stats28 --cli local/bglint28 --materials inputs
python bench/compatibility.py bakes20 bakes28 replay.csv --guarded-bakes
python bench/compatibility.py local/bglint20 local/bglint28 compatibility.csv --since-1
python bench/compatibility.py local/bglint24 local/bglint28 since24.csv --since-1
```

## 试用范围与许可

目前供项目所有者本地验证。尚无主许可证和经确认的外部试用授权。提交历史只显示一个 EggFine 作者标识，无法据此确认完整权属、任职期间的工作成果归属或再许可权。第三方声明覆盖 [LodePNG、网格与素材](../../THIRD_PARTY.md)以及 [WebAssembly 运行库](../../web/NOTICES.md)。这些声明不授予 bGlint 主项目许可。所有者需确认权属、主许可证或书面试用范围、获准版本和接收团队，再决定是否启动。

本轮没有发送邀请，也没有经同意的外部记录。三个独立团队完成首批使用、至少两个团队在间隔 14 个 UTC 日历日后主动使用第二批不同素材，才达到继续扩大试用的目标。没有真实使用记录时，无法判断最常见的障碍。缺少复用时，优先复现影响团队数最多的问题，或重新评估实际收益。下载、内部测试、自动重建与同一批资产改名均不计入。

### 获准后使用的本地流程

先阅读[参与说明](participant.md)，只在团队同意时导出。导出和聚合都不联网。工具只写新文件。以下数字仅为命令示例，应使用实际观察值。未知项目可省略，汇总会区分未知与零。

```sh
python bin/bglint_trial.py export first.json --version 2.8.0 --report pairs/report.json --outcome used --first-result-minutes 12 --import-failures 1 --manual-fallbacks 0 --consent
python bin/bglint_trial.py export problem.json --version 2.8.0 --previous first.json --outcome abandoned --obstacle workflow --consent
python bin/bglint_trial.py export second.json --version 2.8.0 --report new-materials/report.json --previous first.json --baseline-report pairs/report.json --new-batch --voluntary --outcome used --consent
```

* 首次可用耗时从开始安装算到项目中第一次正确导入并可预览。失败次数按本次尝试计，手动回退按材质数计。汇总列出每项已填记录数。选择 failed 或 abandoned 时应选择一个主要障碍。
* 参与者只保留必要记录。第二批必须由团队主动选择，使用另一批项目素材。工具在本地比较两份批处理报告的法线和粗糙度输入摘要，不导出摘要。它能排除改名、切换工具版本或重复构建，无法区分新资产与旧素材的小修订。仍需人工核实。不要提交两份批处理报告。
* 项目方需独立确认每个团队的资格、授权和素材更换声明，一队一个随机代号，单独在本地 reviewed.txt 中逐行记录。只汇总经同意且已核实的团队。请勿将代号对照表、输入或个人信息提交到仓库。

```sh
python bin/bglint_trial.py summary first.json second.json --reviewed reviewed.txt
```

旧版事件仍可读。voluntary_returning 计入自述的后续使用。confirmed_different_returns 还要求新事件链接到同一团队的首批事件并通过本地素材比较。target_met 使用后者，按团队去重。重复事件直接报错。受影响团队数与事件数分列，来自同一团队的重复报告只增加事件数。计数无法替代所有者的发布决定。
