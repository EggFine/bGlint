# bGlint 2.16 · 升级与本地验收

项目复核现在可以预览工作量、中断后续测。Studio 增加固定镜头扫光诊断。默认烘焙仍用 `fit`，`guarded` 仍在单层和径向之间整张选择。现有着色器、项目报告格式、KTX2 布局和交付规则保持兼容。保留旧 SDK 和上次成功目录，先在新目录试跑。

## 第一次使用

在源码根目录运行下列命令。已解压 SDK 可将 `tools` 换成 `bin`，把 CLI 路径改为 `bin/bglint`。Windows 下使用 `bin/bglint.exe`。Studio 包中的 `bGlint.html` 可直接打开，浏览器限制本地文件时运行 `python open_studio.py`。单独下载 HTML 时，请把命令中的文件名改为实际路径。浏览器实测需要 Python 3.11+、Playwright 和 Chromium。

```sh
python tools/bglint_batch.py examples/verify.json --cli build/bglint --out pairs
python tools/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --resume checks --plan --offline
python tools/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --resume checks --plan --chromium /path/to/chromium
python tools/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --resume checks --out review --chromium /path/to/chromium
```

离线计划给出范围，启动浏览器核对本机 WebGL 设备后给出条数。两者都只读，均无需连接远程服务。每项都需要完整的重复测量。中断后在正式结果尚未生成时原样重跑最后一行即可。保留 `checks`，为每次已完成的复核换一个全新的输出目录。`--previous` 仍可加载完整报告，`--baseline` 只用于比较。软件对照请在计划和实测时一致使用 `--software`。

在 `review/report.html` 中核对候选、实际选用的布局和拦截原因。以下示例显式把 waves 整张退回常规单层，在全批通过后生成 `approved/release`。仅在核对 `layouts.json`、纹理与解码器一致后切换引用。常规与径向分别使用 `glintSingle` 和 `glintRadial`。均需完整 mip、线性采样及与输入相符的法线方向和寻址方式。

```sh
python tools/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --chromium /path/to/chromium --resume checks --previous review --single waves --policy block --out approved
python tools/bglint_verify.py approved --summarize --baseline review --out diff
```

[恢复规则与中断试验](../v213/README.md)列出缓存的有效条件。状态为超限的测量在恢复后仍会触发检查。缓存中不保存放行和手动回退决定。诊断时在「材质实测」选择「固定镜头扫光」，下载轨迹并在「3D 场景」查看最差帧对。[2.14 结果](../v214/README.md)显示，某些通过的材质也出现相同的误差变化，因此不把诊断用作放行依据。

## 失败后回退

新目录缺失 `release` 或发布清单校验失败时，继续使用上一版成功目录、与其匹配的着色器和 SDK。若已切换引用，将其改回上次成功目录。按清单中的字节数和 SHA-256 重新检查纹理，修复原始输入或重新烘焙，再选新目录执行严格复核。旧版报告可用于比较，工具链变化会使测量缓存失效。

[升级演练](upgrade.json)使用 2.12 SDK 生成的 waves 成功目录。截断新的一对文件中的第二份，即使指定回退也无法导出。旧目录保持完整，重新复制后清单与纹理的摘要一致。修复后按计划重测全部三条轨迹，两代工具能离线汇总对方报告。可使用 `tests/upgrade.py` 复现，参数依次是旧版 waves 的 approved 目录、旧版 bin/bglint_verify.py、新版 CLI、新版 Studio 和全新的结果目录，最后附加 `--chromium /path/to/chromium`。

## 证据与限制

| 范围 | 核对内容 |
|---|---|
| [2.13 复核批次](../v213/motion.csv) | 两套各 50 种材质，五轮，按轨迹比较旧版和新版读数、最终判断和布局 |
| [2.14 固定镜头](../v214/decision.json) | 197 次原生过滤测量与独立显式过滤对照，定位误差来源 |
| [2.15 单层研究](../v215/README.md) | 实际打包后重读 24 种已见过的材质，保留 288 条对照及 1K 和 4K CPU 记录 |
| [旧版选择](replay.csv) | 27 种材质的选择、每种 96 个已有探针、297 层有效载荷 |
| [2.0 旧格式](compatibility.csv)和[2.8 旧格式](since28.csv) | 每轮 18 种配置、22 份输出，核对布局、描述与每级数据。写入程序的版本元数据会变化 |
| [WebGL](software-uv.json)及 [Vulkan](software-vk.csv) | SwiftShader 的 352 项图集检查、144 项原生过滤检查、最高 LOD 4。4K 和 8K 每档各两种 CPU 和三种 Vulkan 输出 |
| [本地汇总](local.json) | 物理集显、独显和外部使用均待验证。软件渲染和本地复算均不计为实机性能或团队试用 |

## 在本地重算

在源码、解压后的 SDK 或证据包根目录运行以下命令。前三行只需要 Python 3.11+ 标准库。验收脚本保留默认的 2.12 口径，请显式传入版本。最后两项使用另行下载并解压的证据包和逐像素包，后者需要 NumPy。结果文件必须是新路径。

```sh
python tests/evidence212.py
python tests/evidence216.py
python bench/acceptance.py local-check.json --version 2.16.0
python tests/evidence216.py --evidence /path/to/bGlint-2.16.0-evidence
python tests/evidence216.py --sweep /path/to/bGlint-2.16.0-sweeps
```

完整重跑兼容性测试时使用 [2.8 流程](../v28/README.md)，另保留 2.0 和 2.8 的基准 CLI。CPU 与 Vulkan 计算验证可运行 `python bench/compute.py build/bglint_vk costs --cpu build/bglint --discard-after-validation`，需要 Vulkan 和 Khronos KTX 验证工具。软件后端这一轮与其他测试并发，只用于验证格式和完整性。单层研究的 CPU 成本在其他计算完成后单独测量。

实机有待按[设备流程](../v27/README.md)在每类硬件上独立启动至少三次，每次预热四对并交替测量 24 对。绘制时间中位数增幅上限 5%，P95 上限 10%，另需检查原生各向异性岛边。用 `bench/acceptance.py` 时传入 `--version 2.16.0` 和匹配的 Studio，确认适配器一致后再传入 `--same-adapter`。未改变主许可证，未邀请团队，未发布正式 Release。第三方声明见 [THIRD_PARTY.md](../../THIRD_PARTY.md) 和 [WebAssembly 声明](../../web/NOTICES.md)。
