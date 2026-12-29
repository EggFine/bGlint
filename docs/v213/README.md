# 2.13 · 可恢复的项目复核

以 [成对烘焙](../v26/README.md) 得到的 pairs 为例。请为检查点和每次正式输出各准备独立目录。在安装包中用 bin 替换 tools。只在可信的本地工作区读写缓存。

```sh
python tools/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --resume checks --plan --offline
python tools/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --resume checks --plan --chromium /path/to/chromium
python tools/bglint_verify.py pairs --html bGlint.html --paths examples/motion.json --resume checks --out review --chromium /path/to/chromium
```

计划模式只向标准输出打印 JSON，不创建缓存、报告或发布文件。measure 表示要测，reuse 表示读数和当前 WebGL 设备已经核对，confirm_device 表示需要确认浏览器与设备，invalid 表示须先修复输入。measurements 为最少与最多需要实测的轨迹数，每条仍要求完整重复。发现损坏输入时计划返回 1。离线模式仅需 Python 3.10+ 和本地文件，无法确定设备时不承诺命中。软件测试须在各次调用中一致使用 `--software`。

每完成一条轨迹的全部重复，工具把临时文件刷新后原子改名。中断后使用同一条命令继续。若正式输出已存在，请另选新输出目录。每次都会检查两份 KTX2、输入摘要与设置、完整轨迹、烘焙器、复核脚本、Studio 与着色器、浏览器、实际 WebGL 设备及重复次数。损坏记录、半写文件、重复不稳定或证据不足的轨迹不复用。上次超限的记录继续超限。中断遗留的 .measuring- 临时文件可在任务结束后清理。无需保留检查点时可删除独立缓存目录。

`--previous` 继续接受完整报告并可与检查点并用。`--baseline` 只比较结果。严格交付仍须显式传递 `--policy block` 和必要的整材质 `--single NAME`。恢复流程没有选用或放行权限。保留上次成功目录，在新目录核对 release/layouts.json、KTX2 与解码器再切换引用。

## 验证方法

`python tests/resume.py` 启动子进程，以两份历史读数覆盖通过和超限，在四项检查的第 1、2、4 项落盘后和第 3 项写入中强制退出，验证恢复时只需 3、2、0、2 项。另改动设备、读数、重复、绑定与轨迹，损坏其中一条时只重测一条。使用实际浏览器运行 `tests/verify.py` 可检查计划、重测、严格导出和回退。使用 [两套项目批次](../v29/README.md) 运行 `bench/verify_imports.py` 时追加 `--checkpoint`，在空的复核目录中复现五轮工作负载。

### 真实进程中断

在两套 2.9 工作目录之一的冷批次上运行下列命令。脚本会复制两对材质到临时目录，所有中断、损坏与严格导出都在该副本内完成。

```sh
python bench/review_crash.py work bGlint.html crash-results --chromium /path/to/chromium
```

[实测结果](crash.json) 使用 2.12 Studio 与 2.13 复核工具，SwiftShader WebGL 2。Bricks004 和 Wood001 各两条相机轨迹、每条两次测量。先从零测量四条，显式回退两种材质，保存交付文件摘要。再启动新任务，第二条记录落盘后强制退出进程。离线计划显示需测 2 至 4 条，核对实际 WebGL 设备后为 2 条。取消手工回退再继续，Bricks004 的已保存超限记录拦住了整批。随后损坏一条缓存，显式回退重跑时只测一条，四份读数摘要、两份 KTX2 和清单与首次相同。最后截断 Wood001 的第二份纹理，即使指定回退也无法导出，上次成功目录保持不变。此处用历史材质复现故障，不能估计真实项目中断率。

### 500 次检查回放

复用两套 2.9 项目已烘焙好的输入，在新的复核目录中启用检查点。使用 2.13 复核脚本、2.12 Studio、Chromium 156.0.8078.79 和 SwiftShader WebGL 2。每套 50 种材质，每条重复两次。将[十份新汇总](motion.csv)和[旧批次](../v29/motion.csv)及对应的原始报告逐项核对。

| 两套合计 | 实测 | 复用 | 校验内容 |
|---|---:|---:|---|
| 冷启动 | 100 | 0 | 两套均无历史测量 |
| 改一张 | 2 | 98 | 每套各有一项失效 |
| 改十张 | 20 | 80 | 未改动的材质全部命中 |
| 只改镜头 | 100 | 0 | 原贴图继续使用，轨迹失效 |
| 完全不变 | 0 | 100 | 全部重用完整记录 |

共实测 222 条、复用 278 条。逐项检查缓存命中、测量判断、最终布局、解码器和文件摘要，错误复用、漏测和错误放行均为零。500 次检查各有两次重复、两路纹理和两项误差，4,000 个绝对值与对应历史记录的最大差异为零。此批使用默认报告模式，没有生成交付目录。严格模式的拦截与回退另见上面的中断演练和 [2.16 跨版本恢复](../v216/upgrade.json)。

表中 rebaked 来自历史烘焙阶段，seconds 记录本轮复核耗时。预烘焙输入和并发测试环境均不适合据此推算构建加速比。解压证据包后可运行 `python tests/evidence216.py --evidence .` 复算。
