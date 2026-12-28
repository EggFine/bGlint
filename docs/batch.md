# 批量烘焙和本地缓存

2.8 的成对烘焙、项目轨迹和发布拦截见[复核说明](v28/README.md)。

批处理需要 Python 3.9+ 标准库和同一平台的 bglint 程序。示例从源码根目录运行。

```sh
python3 tools/bglint_batch.py examples/batch.json --cli build/bglint --out export-a --cache .bglint-cache --jobs 2 --threads 2 --memory-mib 2048
python3 tools/bglint_batch.py examples/batch.json --cli build/bglint --out export-b --cache .bglint-cache --jobs 2 --threads 2
```

安装后可执行 `python3 bin/bglint_batch.py examples/batch.json --out export-c`。
脚本默认寻找同一目录中的 bglint 或 bglint.exe。Windows 可将 python3 换成 py。
请使用全新输出目录，磁盘需留出成品、可选缓存和临时写入的空间。

## 任务和输出

- [示例清单](../examples/batch.json)使用 UTF-8 JSON，schema 为 1。每项必填 name、normal、roughness。输入路径相对清单。名称须以英文字母或数字开头，仅可包含英文字母、数字、连字符和下划线，最长 96 字符。禁止 Windows 保留名，输出名忽略大小写检查冲突。
- 可选 method、format、address、channel 与同名 CLI 参数一致。布尔项有 flip_y、feedback、legacy、no_joint。整数项有 max_layers、padding。图集可指定 islands 文件。单项组合限制与 CLI 相同。忽略线程数和名称后内容相同的任务只运行一次。
- 每项写入 `名称.ktx2`。BC5 + BC7 另写 `名称-second.ktx2`，具体通道看[压缩文档](compression.md)。report.json 按原清单顺序列出来源 bake、previous、cache 或 reuse，输入和输出摘要及原始 CLI 报告。缓存项的 bake_ms 来自首次计算，批次耗时使用外层 wall_ms。
- 先检查尺寸、命名和预算，再向同级临时目录写入。所有任务成功后一次重命名。失败时不发布残缺输出，已验证的独立缓存可继续复用。不同进程应使用不同输出目录。
- `--jobs` 控制同时运行的进程数，`--threads` 控制每个进程的线程数，默认均为 1。调度预算默认为 2048 MiB。每项计入 32 MiB 固定开销、两倍输入文件大小以及每像素 48 字节（简单单层）或 192 字节（其余）。限制同时派发的估计总量，单项超出预算时提前失败。实际峰值受解码器、线程栈和分配器影响，需预留余量。此参数无法强制操作系统限制 RSS。
- 缓存键包括程序本身、全部输入字节的 SHA-256、规范化选项和键版本。每次加载校验成员、长度与摘要，文件损坏时重算并以临时文件替换。缓存仅适合可信本机目录，可直接清理。使用新构建会重新计算。任务执行期间请保持输入和程序不变。

## 测量

[一次批量复测](v14/batch.csv)使用清单中的三项任务，先用空缓存再原样复跑。
四个线程用于单个任务时耗时 2.16 秒，命中后 40 毫秒。两个并发任务各用两线程时耗时 2.39 秒，命中后 43 毫秒。样本里 1K 岩石任务占了大部分计算量，增加并发在这次测量中更慢。
脚本每 5 毫秒对批处理及子进程 RSS 求和，会重复计算共享页并可能错过瞬时峰值。四次输出逐文件 SHA-256 相同。复测需要 psutil。

```sh
python3 bench/batch.py build/bglint fresh.csv
```

[内存对照](v14/memory.csv)在 Linux Release 下使用四线程，分别用 wait4 读取单个 CLI 进程峰值。
将 examples/generate.py 中 N 设为 1024，生成的两个文件各平铺 4×4，vMF 处理 4096² 时从 599.2 MiB 降到 389.7 MiB。1K Rocks Ground 01 单层 auto 从 81.9 MiB 降到 79.1 MiB。
两组分别串接每级 KTX2 有效载荷计算 SHA-256，排除版本元数据，改动前后完全一致。
SDK 可用 `bakeOwned(std::move(level), options)` 在原缓冲区归一化，并将所有权转给第零级。

## 1.7 增量导出

```sh
python3 tools/bglint_batch.py examples/batch.json --cli build/bglint --out initial
python3 tools/bglint_batch.py examples/batch.json --cli build/bglint --previous initial --out revision --cache .cache --cache-mib 512
```

`--previous` 指向上次完整导出目录。使用内容键查找，改名仍可命中。核对程序、输入、选项、所有输出的长度与 SHA-256 后复制到新目录。来源记为 previous。任意一张损坏会放弃整组，继续尝试缓存或重算。复用使用独立文件，原目录保留。仅使用可信本地报告，摘要用于检测损坏。
`--cache-mib` 限制完成批次后可识别的缓存项总大小，按最后修改时间从旧到新移除。开启限额时缓存命中会刷新修改时间。构建期间可能暂时超过限额。清理时应独占缓存目录。

清单 method 支持 guarded 和 ellipse。可在压缩 auto 任务里启用布尔选项 perceptual，不能和 feedback 同时使用。

[增量复测](v2/incremental.csv)使用 128 张平移后的 128² 程序材质和 32 个别名，4 个进程，每进程 1 线程。冷构建 3.924 秒。无修改复用 0.113 秒，替换 2 张输入后 0.160 秒，逐一核对 160 份输出摘要，只有预期的两份发生改变。耗时包含调度、文件读写和校验。复测用 `python3 bench/incremental.py build/bglint new.csv`，需 Pillow、psutil。
