# bGlint 2.12 · 本地验收与升级

## 合入前先看实际选用的布局

打开 Studio 的「材质实测」，三个页签分别展示独立验收、扫光对照和历史轨迹。在独立验收表中选材质和运动类型，点击轨迹名可下载包含 12 个姿态的 JSON。在 3D 场景中载入项目轨迹并复核。选择 23 或 45 帧可检查两个姿态之间的变化，导出的项目配置仍为 12 帧。请使用近期桌面浏览器，若本地文件受限，在 Studio 包内运行 `python open_studio.py`。

批量处理时，请先备份旧版 SDK、着色器与上次成功目录。在新路径试跑。原始单层与径向解码器分别为 glintSingle 和 glintRadial。保持线性 UNORM、完整 mip、寻址方式和法线方向一致。升级会改变 CLI 摘要，已有缓存需要重新验证。不要用本次试验的 KTX2 替换生产文件。

在源码根目录执行下列命令。已安装 SDK 可把 tools 换成 bin，省略 `--cli build/bglint`。批量烘焙需要原生 CLI，首次测量需要 Python、Playwright、Chromium 和自包含的 Studio。仅汇总已有复核报告时只需要 Python 3.10 或更新版本。

```sh
python tools/bglint_batch.py examples/verify.json --cli build/bglint --out pairs
python tools/bglint_verify.py pairs --paths examples/motion.json --html bGlint.html --chromium /path/to/chromium --out review
python tools/bglint_verify.py review --summarize --out summary
```

确认原始候选、已选方案和拦截原因后再执行严格检查。示例中 waves 整张采用常规单层。导出目录只在全部通过时出现，核对 `approved/release/layouts.json` 与实际文件后再切换引用。保留上次成功目录可直接回退。

```sh
python tools/bglint_verify.py pairs --paths examples/motion.json --html bGlint.html --chromium /path/to/chromium --previous review --out approved --policy block --single waves
python tools/bglint_verify.py review --summarize --baseline approved --out diff
```

第二行演示将原始报告与已回退的版本比较。日常运行时，将 review 换成新复核，approved 指向上次成功目录。基线与缓存是两个独立参数，前者用于比较，后者用于跳过重复测量。HTML 可直接打开。不要把缺少证据理解成画质通过。

## 证据与决策边界

| 验收项 | 本轮证据 | 使用范围 |
|---|---|---|
| 批次 | [两套各 50 种材质](../v29/README.md) | 追踪候选和最终布局，比较可比的测量，保留严格规则 |
| 扫光 | [72 组对照](../v210/README.md)，924 个相邻帧对，390 个显式过滤位置 | 诊断特定路径的误差增量，不估计通用故障率 |
| 单个候选 | [24 种独立材质和 288 条验收轨迹](../v211/README.md) | 六次平面扫光仍超限，停止推广。保留原默认策略与采样方式 |
| 旧材质 | [27 种、每种 96 个探针](replay.csv) | 选择、检查值、297 层有效载荷与历史基准一致 |
| 旧格式 | [对照 2.0](compatibility.csv)与[对照 2.8](since28.csv) | 两轮各 18 种配置、22 份输出，描述和每层内容一致。写入程序版本会变化 |
| 软件设备 | [岛边与最高 LOD](software-uv.json)及 [4K、8K](software-vk.csv) | SwiftShader 重测，图集 352 项、原生过滤 144 项，含最高 LOD 4。两档尺寸各有 CPU 两种、Vulkan 三种输出通过格式校验 |
| 物理显卡 | [本地汇总](local.json) | 集显与独显均待验证。[2.7 的 648 对计时](../v27/control.json)全部排除在实机预算之外 |
| 外部使用 | [本地空记录](trials.json) | 未邀请团队，无外部样本。没有复用率、首用耗时、回退频率或障碍排名的估计 |

这轮数据来自多项并发运行的云端任务。Vulkan 表中的 dispatch 和 wait 可能重叠，不能相加作为总耗时。没有据此推断实时帧率、实机预算或不同后端的相对性能。

## 离线核验

从源码根目录执行。前四行使用 Python 3.11+ 标准库。最后一行增加 NumPy，并可在末尾传入 CLI 路径核验真实容器。每个结果目录和输出文件均应为新路径。

```sh
python tests/light.py
python tests/evidence212.py
python bench/acceptance.py local-check.json
python tests/evidence212.py --evidence /path/to/bGlint-2.12.0-evidence
python tests/holdout_checks.py build/bglint
```

可选证据包包含独立的 `audit.py`，无需下载材质即可重算两批报告、整张选择、四组完整画面、924 对分项和独立验收的区间。证据包保存纹理摘要，不含整个项目的纹理输入和导出物。重新烘焙需按各节清单准备输入。兼容性复测使用[旧版说明](../v28/README.md)中的相同工具链，将待测版本替换为 2.12，另保留 2.0、2.8 基准。

## 物理设备与使用记录

按[设备流程](../v27/README.md)对每类物理设备分别建立一个目录。每个目录内有 matrix、islands.json 和 cost/vk.csv。确保同一类内浏览器和 Vulkan 选中同一适配器，经本机核对后方可传入确认标志。每种配置至少独立启动 3 次，每次预热 4 对、交替测量 24 对。在同一设备分别比较 guarded 与常规单层，绘制时间中位数增幅上限为 5%，P95 上限为 10%。噪声跨过门槛时补测，不明确或超预算时保持手动选择。若只测部分网格，在采集和汇总时传入相同的 `--mesh` 列表，结论只适用于所测网格。

```sh
python bench/acceptance.py devices.json --studio bGlint.html --integrated igpu --discrete dgpu --same-adapter
```

汇总器重读原始启动记录、UV 与成本表。它拒绝软件渲染、混用构建和重复启动记录。设备名称与操作人员确认无法替代对物理机器的核实。未提供的设备显示 pending，结果不会自动发布。纯软件复测时可通过 `python bench/compute.py build/bglint_vk costs --cpu build/bglint --discard-after-validation` 逐个校验并释放新生成的测试纹理。

当前仅供所有者本地验证。未确定主许可证、贡献权属或对外试用范围，未发出邀请。[第三方声明](../../THIRD_PARTY.md)和 [WebAssembly 声明](../../web/NOTICES.md)仅覆盖列出的组件。保留[本地试用记录规范](../v28/participant.md)。需要三个独立团队使用自己的首批素材且至少两个团队间隔 14 个 UTC 日历日后主动使用不同的第二批，才达到继续评审的目标。仅在另行获得授权与同意后，才可用 `--reviewed` 和重复的 `--record` 在本地汇总经核实的同版本记录。没有观察期或有效样本时不判断需求强弱。
