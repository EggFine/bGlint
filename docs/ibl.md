# 在实拍环境光下复核高光

`bglint_ibl` 比较同一材质的单层 auto 和实验性 radial。需要线性 RGBE 全景图，
支持 Radiance 的 `FORMAT=32-bit_rle_rgbe`、`-Y 高 +X 宽` 逐行 RLE。
法线为 OpenGL 方向，粗糙度读 R 通道。输入的绝对亮度会影响 log 误差。

```sh
bglint_ibl examples/normal.png examples/roughness.png studio_small_08_1k.hdr 8192
python bench/illumination.py build/bglint_ibl env results.csv --download
```

第二条命令显式下载两张 Poly Haven 1K CC0 全景，校验固定 SHA-256。
也可预置 `env/studio_small_08.hdr` 和 `env/venice_sunset.hdr`，去掉下载选项。
输出 CSV 需使用新路径。核心库 `bglint/ibl.hpp` 接受内存里的线性浮点 RGB。
经纬图以 +Z 为上，水平环绕，极点夹紧。使用 GGX 重要性采样、Schlick 菲涅耳和
相关 Smith 遮蔽。radial 的积分使用实际采样分布的概率密度，单独计算随角度变化的响应。

工具在第 2 级（小图取末级）的 4×4 格点取 16 个区域、每处两个视角，
F0 固定为 0.9。参照值是区域内原始 RGBA8 纹素分别积分后按面积加权的均值。
对每个候选值和参照值分别取 log(1+RGB)，汇总为 96 个标量差的均方根。越低越好。

| 环境 | 材质 | 单层 auto | radial |
|---|---|---:|---:|
| studio_small_08 | waves | 0.13409 | 0.13617 |
| studio_small_08 | rocks | 0.08564 | 0.08804 |
| venice_sunset | waves | 0.02371 | 0.02208 |
| venice_sunset | rocks | 0.04726 | 0.05316 |

表中每次积分取 8192 点。[原始数据](v13/ibl.csv)保留 1024 点复测。
例如日落环境下 rocks 的 auto 从 0.05172 变成 0.04726，说明采样预算会影响结论。
这里只检查局部表面反射，有限采样仍有误差，未模拟遮挡、间接反弹或整帧运动。
radial 在四组中只有一组更低，继续保留为显式实验选项。
Studio 的交互预览仍采用解析光照。真实 HDR 积分通过原生程序或 SDK 运行。
